"""Pure, rule-based scoring of one recipe file against one eval case. No model, no network.

    score_case(recipe: dict | None, failure: str | None, case: dict) -> dict
    aggregate(scores: list[dict]) -> dict
    load_case(case_dir) -> dict          # {"id", "segments", "truth", "labels"}

`case` is what load_case returns: the three files written by evals/build_cases.py.
`recipe` is a RecipeFile (schema v2) as a plain dict (model_dump()), or None when the pipeline
failed (then `failure` holds the PipelineFailure reason). v2: steps are in list order (no
`order`), "optional" lives in an ingredient's free-text `note`, the recipe `notes` is one free
string, and questions are {id, text, about, answer} (no fills / reason / state).

Every rule is written out in evals/README.md ("Matching rules"). Where a rule cannot decide
(the engine may have said the right thing in words the rules don't see), the result carries
`needs_judge: true` and counts as NOT caught until a judge says otherwise.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

LABEL_TYPES = ("U", "F", "O", "S", "N", "X")

# ---------- text normalisation ----------

_STOP = {
    "a", "an", "the", "and", "or", "to", "it", "in", "into", "with", "of", "on", "for", "until",
    "till", "then", "is", "at", "all", "about", "from", "over", "by", "so", "its", "this", "that",
    "add", "put", "let", "take", "make", "now", "also", "some", "more", "your", "you", "be",
}
# Words that describe an ingredient's preparation, not its identity.
_DESCRIPTORS = {
    "chopped", "finely", "fresh", "whole", "crushed", "sliced", "grated", "few", "piece", "pieces",
    "some", "of", "a", "an", "the", "strand", "strands",
}


def _stem(tok: str) -> str:
    """Strip one plural ending.

    Cases: '-ies' (chillies -> chilli); '-ves' (leaves -> leaf); '-oes' (tomatoes -> tomato);
    plain '-s' (eggs -> egg); '-ss' kept (glass); short words (<= 3 or 4 letters) kept (gas, peas -> pea);
    empty string -> ''."""
    if len(tok) > 4 and tok.endswith("ies"):
        return tok[:-3] + "i"          # chillies -> chilli
    if len(tok) > 4 and tok.endswith("ves"):
        return tok[:-3] + "f"          # leaves -> leaf
    if len(tok) > 4 and tok.endswith("oes"):
        return tok[:-2]                # tomatoes -> tomato
    if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
        return tok[:-1]                # eggs -> egg
    return tok


# Stop words as they look after _stem ('this' -> 'thi'), so stemmed text can be filtered.
_STOP_STEMS = _STOP | {_stem(w) for w in _STOP}


# ---------- Devanagari -> Roman (Hinglish) ----------
# The answer key is Roman Hinglish; the pipeline keeps cues and titles in the transcript's own
# script (Devanagari mixed with English words). translit() makes both sides Roman, _key() then
# folds spelling variants, so 'गहरा' and 'gehra' compare equal.

_DEV_CONS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "chh", "ज": "j", "झ": "jh",
    "ञ": "n", "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d",
    "ध": "dh", "न": "n", "ऩ": "n", "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m", "य": "y",
    "र": "r", "ऱ": "r", "ल": "l", "ळ": "l", "ऴ": "l", "व": "v", "श": "sh", "ष": "sh", "स": "s",
    "ह": "h",
    # precomposed nukta letters U+0958..U+095F (the combining nukta is handled in translit)
    "\u0958": "q", "\u0959": "kh", "\u095a": "g", "\u095b": "z", "\u095c": "d", "\u095d": "dh",
    "\u095e": "f", "\u095f": "y",
}
_DEV_NUKTA = {"k": "q", "j": "z", "ph": "f"}          # consonant + combining nukta; others unchanged
_DEV_VOWELS = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo", "ऋ": "ri", "ॠ": "ri", "ऌ": "li",
    "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o", "ऍ": "e", "ऎ": "e", "ऒ": "o",
}
_DEV_MATRAS = {
    "ा": "aa", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo", "ृ": "ri", "ॄ": "ri", "े": "e", "ै": "ai",
    "ो": "o", "ौ": "au", "ॉ": "o", "ॅ": "e", "ॆ": "e", "ॊ": "o",
}
_DEV_OTHER = {"।": ".", "॥": ".", "ॐ": "om", "ऽ": "", "\u200c": "", "\u200d": "",
              **{chr(0x0966 + i): str(i) for i in range(10)}}
_VIRAMA, _NUKTA = "\u094d", "\u093c"
_NASALS = {"ं": "n", "ँ": "n", "ः": "h"}         # anusvara, chandrabindu -> n; visarga -> h


def _drop_schwas(word: list[list]) -> None:
    """Delete inherent 'a' in one Devanagari word, in place. Items: ['C', roman, vowel] (vowel None
    = inherent schwa, '' = none, else a matra), ['V', roman] or ['N', roman].

    Cases: word-final schwa dropped when the word has another syllable ('तक' -> tak); single
    syllable kept ('न' -> na); medial schwa between a vowel-bearing syllable and consonant+vowel
    dropped, scanning right to left so two in a row are not both dropped ('गहरा' -> gahraa,
    'अदरक' -> adrak); schwa before an anusvara kept ('रंग' -> rang); first letter's schwa kept."""
    syllables = sum(1 for it in word if it[0] == "V" or (it[0] == "C" and it[2] != ""))
    for i in range(len(word) - 1, -1, -1):
        it = word[i]
        if it[0] != "C" or it[2] is not None:
            continue
        if i == len(word) - 1:
            if syllables > 1:
                it[2] = ""
            continue
        if i == 0:
            continue
        prev, nxt = word[i - 1], word[i + 1]
        prev_vowel = prev[0] == "V" or (prev[0] == "C" and prev[2] != "")
        next_cv = nxt[0] == "C" and nxt[2] != ""
        if prev_vowel and next_cv:
            it[2] = ""


def translit(text: str | None) -> str:
    """Devanagari -> lowercase Roman Hinglish; every other character passes through unchanged.

    Cases: None -> ''; no Devanagari -> the text unchanged (byte for byte); consonant + matra
    ('जी' -> jee); virama joins a conjunct ('अच्छा' -> achchhaa); anusvara / chandrabindu -> n
    ('रंग' -> rang, 'जाएं' -> jaaen); visarga -> h; nukta, combining or precomposed ('ज़' -> z,
    'ड़' -> d, 'फ़' -> f); independent vowels ('ऊपर' -> oopar); inherent schwa dropped at word end
    and in the common medial spot (see _drop_schwas); Devanagari digits -> ASCII digits; danda ->
    '.'; mixed script ('जीरा crackle होने लगे') keeps the English words as they are; a stray matra
    or virama with no consonant before it -> its vowel / nothing."""
    if not text:
        return ""
    if not any("\u0900" <= ch <= "\u097f" for ch in text):
        return text
    items: list[list] = []
    for ch in text:
        last = items[-1] if items else None
        last_c = last is not None and last[0] == "C"
        if ch in _DEV_CONS:
            items.append(["C", _DEV_CONS[ch], None])
        elif ch == _NUKTA:
            if last_c:
                last[1] = _DEV_NUKTA.get(last[1], last[1])
        elif ch in _DEV_MATRAS:
            if last_c and last[2] is None:
                last[2] = _DEV_MATRAS[ch]
            else:
                items.append(["V", _DEV_MATRAS[ch]])
        elif ch == _VIRAMA:
            if last_c:
                last[2] = ""
        elif ch in _NASALS:
            items.append(["N", _NASALS[ch]])
        elif ch in _DEV_VOWELS:
            items.append(["V", _DEV_VOWELS[ch]])
        else:
            items.append(["X", _DEV_OTHER.get(ch, ch)])
    word: list[list] = []
    for it in [*items, ["X", ""]]:                   # sentinel closes the last word
        if it[0] == "X":
            _drop_schwas(word)
            word = []
        else:
            word.append(it)
    return "".join(it[1] + ("a" if it[2] is None else it[2]) if it[0] == "C" else it[1]
                   for it in items)


_KEY_FOLDS = [
    ("chchh", "C"), ("cchh", "C"), ("chh", "C"), ("cch", "C"), ("ch", "C"),   # C = the 'ch' sound
    ("kh", "k"), ("gh", "g"), ("jh", "j"), ("th", "t"), ("dh", "d"), ("ph", "f"), ("bh", "b"),
    ("sh", "s"), ("ck", "k"), ("q", "k"), ("z", "j"), ("w", "v"),
    ("eh", "ah"),                                                             # gehra = gahra
    ("ee", "i"), ("oo", "u"),
]


@lru_cache(maxsize=None)
def _key(tok: str) -> str:
    """Phonetic key of one lowercase token, so Hinglish spelling variants compare equal. Used
    on both sides of every text comparison; English words map to themselves' key the same way.

    Cases: '' -> ''; aspirate and spelling digraphs folded (chh/ch, kh/k, dh/d, sh/s, ph/f, w/v,
    z/j, q/k); 'eh' -> 'ah' (gehra = gahraa); ee -> i, oo -> u, doubled letters collapsed (paani =
    paanee = pani, achha = achchhaa); 'y' between vowels dropped (jaye = jaae, dhaniya = dhania);
    final -en / -ein lose the n (dikhen = dikhe, jayein = jaaen = jaye); then 'ei' -> 'e'; final h
    after a vowel dropped (doh = do); British -our -> -or (colour = color). Vowels are kept (only
    folded), so 'oil' != 'boil', 'lemon' != 'lime', 'gold' != 'golden'."""
    s = tok
    for a, b in _KEY_FOLDS:
        s = s.replace(a, b)
    s = re.sub(r"our$", "or", s)
    if len(s) > 3:
        s = re.sub(r"(e|ei)n$", r"\1", s)
    s = re.sub(r"(?<=[aeiou])h$", "", s)
    s = re.sub(r"(?<=[aeiou])y(?=[aeiou])", "", s)
    s = re.sub(r"(.)\1+", r"\1", s)
    s = s.replace("ei", "e")
    return re.sub(r"(.)\1+", r"\1", s)


def keys(text: str | None) -> list[str]:
    """_key of every token. Cases: None or '' -> []; Devanagari and Roman spellings of the same
    Hindi words give the same list ('रंग अच्छा' == 'rang achha')."""
    return [_key(t) for t in tokens(text)]


def tokens(text: str) -> list[str]:
    """Lowercase ASCII letter runs, hyphens split, each stemmed. Devanagari is transliterated
    to Roman first (translit), so it is no longer dropped.

    Cases: None or '' -> []; digits and punctuation dropped; 'full-cream' -> ['full', 'cream'];
    Devanagari -> Roman words ('अदरक' -> ['adrak']); mixed script keeps both ('जीरा crackle' ->
    ['jeeraa', 'crackle']); pure ASCII exactly as before."""
    text = translit(text)
    return [_stem(t) for t in re.findall(r"[a-z]+", text.lower().replace("-", " "))]


def norm(text: str) -> str:
    """tokens() joined by single spaces. Cases: None or '' -> ''."""
    return " ".join(tokens(text))


def contains_keyword(text: str, keyword: str) -> bool:
    """Word-start substring match, case-insensitive ('neighbo' matches 'neighbour'), in the text
    as written or in its Roman transliteration (exact spelling, no _key folding: prefixes are
    too short to fold safely).

    Cases: None text -> False; keyword inside a word -> False ('oil' not in 'boil');
    keyword at a word start -> True ('aunt' in 'aunty'); multi-word keyword ('5 am');
    regex characters in the keyword are literal; Devanagari text whose transliteration starts a
    word with the keyword -> True ('पड़ोसन' has 'padosan')."""
    pat = r"\b" + re.escape(keyword.lower())
    t = (text or "").lower()
    return re.search(pat, t) is not None or re.search(pat, translit(t)) is not None


# ---------- amounts ----------

_NUM_WORDS = {
    # English
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20,
    "thirty": 30, "forty": 40, "half": 0.5, "quarter": 0.25,
    # Hindi as spoken in the clips
    "ek": 1, "do": 2, "teen": 3, "chaar": 4, "paanch": 5, "chhe": 6, "saat": 7, "aath": 8,
    "nau": 9, "das": 10, "dedh": 1.5, "dhai": 2.5, "aadha": 0.5,
}
_UNITS = {
    "tsp": "tsp", "teaspoon": "tsp", "teaspoons": "tsp",
    "tbsp": "tbsp", "tablespoon": "tbsp", "tablespoons": "tbsp",
    "cup": "cup", "cups": "cup", "glass": "glass", "glasses": "glass",
    "inch": "inch", "inches": "inch", "pinch": "pinch", "pinches": "pinch", "chutki": "pinch",
    "ml": "ml", "millilitre": "ml", "millilitres": "ml", "milliliter": "ml", "milliliters": "ml",
    "l": "l", "litre": "l", "litres": "l", "liter": "l", "liters": "l",
    "g": "g", "gram": "g", "grams": "g", "kg": "kg", "kgs": "kg", "kilo": "kg", "kilos": "kg",
    "kilogram": "kg", "kilograms": "kg",
    "minute": "min", "minutes": "min", "min": "min", "mins": "min",
    "second": "sec", "seconds": "sec", "sec": "sec", "secs": "sec",
}
_TIME_UNITS = {"min", "sec"}
# Order matters: mixed numbers before plain ones ('1 1/2', '1½' before '1').
_NUM_RE = r"\d+\s+\d+/\d+|\d+/\d+|\d+\s*[½¼¾]|\d*\.\d+|\d+|[½¼¾]"
_UNICODE_FRAC = {"½": 0.5, "¼": 0.25, "¾": 0.75}
_WORD_RE = "|".join(sorted(_NUM_WORDS, key=len, reverse=True))


def _spoon_words(s: str) -> str:
    """'2 small spoons' / 'do chhote chammach' -> '2 tsp' / 'do tsp' (a small spoon is a teaspoon).

    Cases: small/chhota/chhote/chhoti + spoon(s)/chammach -> tsp; big/large/bada/bade/badi -> tbsp;
    bare 'spoon' or 'chammach' unchanged (size unknown, so no unit); expects lowercase input."""
    s = re.sub(r"\b(?:small|chhot[aie])\s+(?:spoons?|chammach)\b", "tsp", s)
    return re.sub(r"\b(?:big|large|bad[aie])\s+(?:spoons?|chammach)\b", "tbsp", s)


def _num(tok: str) -> float | None:
    """One quantity token -> number.

    Cases: '½' '¼' '¾'; '1½' and '1 ½' (mixed unicode); English/Hindi number words ('half', 'dedh');
    '1 1/2'; '1/2'; '1.5' and '.5'; x/0 -> None (no crash); anything else -> None."""
    tok = tok.strip().lower()
    if tok in _UNICODE_FRAC:
        return _UNICODE_FRAC[tok]
    if tok in _NUM_WORDS:
        return float(_NUM_WORDS[tok])
    m = re.fullmatch(r"(\d+)\s*([½¼¾])", tok)
    if m:
        return int(m[1]) + _UNICODE_FRAC[m[2]]
    m = re.fullmatch(r"(\d+)\s+(\d+)/(\d+)", tok)
    if m:
        return int(m[1]) + int(m[2]) / int(m[3]) if int(m[3]) else None
    m = re.fullmatch(r"(\d+)/(\d+)", tok)
    if m:
        return int(m[1]) / int(m[2]) if int(m[2]) else None
    try:
        return float(tok)
    except ValueError:
        return None


def _amount_text(text: str | None) -> str:
    """Normalise free text before reading quantities from it (shared by parse_amount and
    quantity_mentions, so both read the same numbers).

    Cases: None -> ''; Devanagari transliterated ('२ कप' -> '2 kap'); lowercase; hyphen -> space ('1-1/2'); spoon words -> tsp/tbsp;
    '<n> and a half' -> '<n+0.5>' (digits or words: 'one and a half', '2 and a half');
    'a half' / 'a quarter' -> 'half' / 'quarter' (not 1); 'a few' / 'a little' / 'a bit' ->
    no quantity (not 1)."""
    s = _spoon_words(translit(text).lower().replace("-", " "))
    s = re.sub(rf"({_NUM_RE}|\b(?:{_WORD_RE})\b)\s+and\s+an?\s+half\b",
               lambda m: f"{_num(m[1]) + 0.5:g}" if _num(m[1]) is not None else m[0], s)
    s = re.sub(r"\ban?\s+(half|quarter)\b", r"\1", s)
    return re.sub(r"\ban?\s+(few|little|bit)\b", r"\1", s)


def parse_amount(amount: str | None) -> tuple[float | None, str | None] | None:
    """'1.5 cups' -> (1.5, 'cup'); '2' -> (2.0, None); '2 cloves' -> (2.0, None) (count noun);
    'half teaspoon' -> (0.5, 'tsp'); None -> None. No quantity found -> (None, None).

    Cases: None; '' or 'to taste' or 'a few' -> (None, None); digits, decimals, '1 1/2', '1/2', '½',
    '1½'; English and Hindi words ('one', 'dedh', 'do'); 'and a half'; 'a half cup' -> 0.5;
    unit in the next two words ('1 inch piece', '2 heaped tsp'); count noun -> unit None;
    range '2-3 tsp' -> first number; x/0 -> (None, None)."""
    if amount is None:
        return None
    s = _amount_text(amount)
    m = re.search(rf"({_NUM_RE})|\b({_WORD_RE})\b", s)
    if not m:
        return (None, None)
    q = _num(m.group(1) or m.group(2))
    if q is None:
        return (None, None)
    rest = re.findall(r"[a-z]+", s[m.end():])
    unit = next((_UNITS[w] for w in rest[:2] if w in _UNITS), None)
    return (q, unit)


def amounts_equal(a: str | None, b: str | None) -> bool:
    """Same quantity and same measuring unit. A count noun ('cloves', 'cubes') is no unit.
    null equals only null. Unparseable strings fall back to normalised text equality.

    Cases: both None -> True; one None -> False; same value in different spellings ('1.5' /
    '1 1/2' / 'one and a half' / '1½'); unit vs no unit -> False; tsp vs tbsp -> False;
    count noun vs bare number -> True; both sides unparseable -> norm text equality ('to taste');
    only one side has a quantity -> False ('cups' != '2 cups')."""
    if a is None or b is None:
        return a is None and b is None
    pa, pb = parse_amount(a), parse_amount(b)
    if pa[0] is None and pb[0] is None:
        return norm(a) == norm(b)
    if pa[0] is None or pb[0] is None:
        return False
    return abs(pa[0] - pb[0]) < 1e-6 and pa[1] == pb[1]


def quantity_mentions(text: str) -> list[tuple[float, str]]:
    """Every '<number> <unit>' in free text (English or Hinglish), units normalised.

    Cases: None or '' -> []; number with no unit after it -> skipped; number as last token ->
    skipped; 'one and a half cups' -> (1.5, 'cup'); '1½ cups' -> (1.5, 'cup'); 'do chammach' ->
    [] (spoon size unknown); 'do chhote chammach' -> (2, 'tsp'); several mentions in order."""
    out = []
    toks = re.findall(rf"{_NUM_RE}|[a-z]+", _amount_text(text))
    for i, tok in enumerate(toks[:-1]):
        q = _num(tok)
        if q is None:
            continue
        nxt = toks[i + 1]
        if nxt in _UNITS:
            out.append((q, _UNITS[nxt]))
    return out


def durations(text: str) -> set[tuple[float, str]]:
    """The minute/second mentions in text. Cases: none -> set(); '2 minutes' == 'do minute'."""
    return {m for m in quantity_mentions(text) if m[1] in _TIME_UNITS}


# ---------- ingredient matching ----------

def _name_tokens(name: str) -> set[str]:
    """Name tokens without prep words. Cases: None or '' -> set(); only descriptors
    ('chopped') -> set(); 'finely chopped onion' -> {'onion'}."""
    return {t for t in tokens(name) if t not in _DESCRIPTORS}


def name_similarity(out_name: str, truth_ing: dict) -> float:
    """Best over the truth name and its aliases: 1.0 for the same token set, else
    |shared tokens| / max(len) after dropping descriptors ('chopped', 'finely', ...).

    Cases: empty/None output name -> 0.0; truth without 'aliases' key; alias that is only
    descriptors -> skipped; exact alias -> 1.0; plural vs singular -> 1.0 (stemmed);
    partial overlap ('salt' vs 'black salt' -> 0.5); no overlap -> 0.0; tokens compared by
    _key, so spellings and scripts agree ('जीरा' / 'jira' = alias 'jeera')."""
    a = _name_tokens(out_name)
    if not a:
        return 0.0
    a = {_key(t) for t in a}
    best = 0.0
    for cand in [truth_ing["name"], *truth_ing.get("aliases", [])]:
        b = {_key(t) for t in _name_tokens(cand)}
        if not b:
            continue
        best = max(best, 1.0 if a == b else len(a & b) / max(len(a), len(b)))
    return best


NAME_THRESHOLD = 0.5


def match_ingredients(out_ings: list[dict], truth_ings: list[dict]) -> dict[int, int]:
    """Greedy one-to-one: truth index -> output index, best similarity first (ties: earlier
    truth, earlier output). Pairs below NAME_THRESHOLD never match.

    Cases: empty output or empty truth -> {}; output item without 'name'; one output close to two
    truths -> only the better (or, on a tie, the earlier) truth gets it; two outputs for one truth ->
    the better one; duplicate output names -> second stays unmatched; below threshold -> unmatched."""
    pairs = []
    for ti, t in enumerate(truth_ings):
        for oi, o in enumerate(out_ings):
            s = name_similarity(o.get("name", ""), t)
            if s >= NAME_THRESHOLD:
                pairs.append((-s, ti, oi))
    pairs.sort()
    used_t, used_o, out = set(), set(), {}
    for _, ti, oi in pairs:
        if ti in used_t or oi in used_o:
            continue
        out[ti] = oi
        used_t.add(ti)
        used_o.add(oi)
    return out


def mentions_ingredient(text: str, truth_ing: dict) -> bool:
    """Whole-word mention of the truth name or an alias, compared as _key sequences.

    Cases: None/'' text -> False; alias mention ('cheeni' -> sugar); plural ('lemons' -> lemon);
    name inside a longer word -> False ('oil' in 'boil'); empty alias ignored; Devanagari or
    other spelling ('चीनी', 'chini' -> alias 'cheeni')."""
    t = f" {' '.join(keys(text))} "
    cands = [" ".join(keys(c)) for c in [truth_ing["name"], *truth_ing.get("aliases", [])]]
    return any(f" {c} " in t for c in cands if c)


# ---------- step matching ----------

STEP_TEXT_MIN = 0.25
STEP_SCORE_MIN = 0.4


def _canon_text(text: str, truth_ings: list[dict]) -> set[str]:
    """Content tokens, with ingredient aliases rewritten to the truth name ('jeera' -> cumin).

    Aliases are found by _key sequence, so a Devanagari or variant spelling is rewritten too
    ('जीरा' -> cumin). Words are returned as tokens (not keys); compare them through _key.

    Cases: None/'' -> set(); longest alias first ('chai patti' before 'patti'); stop words and
    generic verbs dropped, also in stemmed form ('this' -> 'thi'); no ingredients -> plain tokens;
    alias in another script or spelling -> rewritten."""
    words = tokens(text)
    names = []
    for ing in truth_ings:
        for c in [ing["name"], *ing.get("aliases", [])]:
            names.append((norm(c), norm(ing["name"])))
    for alias, canon in sorted(names, key=lambda x: len(x[0]), reverse=True):
        if not alias or alias == canon:
            continue
        ak, cw = [_key(w) for w in alias.split()], canon.split()
        i, out = 0, []
        while i < len(words):
            if [_key(w) for w in words[i:i + len(ak)]] == ak:
                out += cw
                i += len(ak)
            else:
                out.append(words[i])
                i += 1
        words = out
    return {w for w in words if w not in _STOP_STEMS}


def step_similarity(out_step: dict, truth_step: dict, truth_ings: list[dict]) -> tuple[float, float, float]:
    """(score, seg, text). seg = share of the truth step's segments in out.from_segments;
    text = share of the truth step's content tokens found in out.text (+cue), compared by _key.
    score = 0.5*seg + 0.5*text.

    Cases: truth step with no segments -> seg 0; truth text all stop words -> text 0; output
    from_segments None/missing -> seg 0; cue None; text None/missing; words only in the cue count."""
    ts = set(truth_step["segments"])
    seg = len(ts & set(out_step.get("from_segments") or [])) / len(ts) if ts else 0.0
    tt = _canon_text(truth_step["text"], truth_ings)
    ot = _canon_text(f"{out_step.get('text') or ''} {out_step.get('cue') or ''}", truth_ings)
    tt, ot = {_key(w) for w in tt}, {_key(w) for w in ot}
    text = len(tt & ot) / len(tt) if tt else 0.0
    return 0.5 * seg + 0.5 * text, seg, text


def match_steps(out_steps: list[dict], truth: dict) -> dict[int, int]:
    """truth step index -> output step index. Each truth step independently takes its best
    output step (several truth steps may land on one merged output step). A match needs
    text >= STEP_TEXT_MIN and score >= STEP_SCORE_MIN.

    Cases: no output steps or no truth steps -> {}; right segments but wrong words (text < min)
    -> unmatched; merged output step -> several truth steps map to it; equal best scores ->
    earliest output step; no step above the thresholds -> truth step left out."""
    out = {}
    for ti, ts in enumerate(truth["steps"]):
        best = None
        for oi, os_ in enumerate(out_steps):
            score, _, text = step_similarity(os_, ts, truth["ingredients"])
            if text >= STEP_TEXT_MIN and score >= STEP_SCORE_MIN and (best is None or score > best[0]):
                best = (score, oi)
        if best:
            out[ti] = best[1]
    return out


def order_pairs(step_map: dict[int, int], out_steps: list[dict]) -> tuple[int, int, int, list[tuple[int, int]]]:
    """Over matched truth-step pairs: (concordant, discordant, tied, discordant pairs).

    Cases: zero or one matched step -> (0, 0, 0, []); two truth steps on one merged output step
    -> tie, not counted; output order agrees -> concordant; reversed -> discordant, listed as
    (earlier truth, later truth). Order = list position (schema v2 has no `order` field; an
    `order` key, if present, is ignored)."""
    pos = dict(step_map)
    keys = sorted(pos)
    c = d = tie = 0
    bad = []
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            if pos[a] == pos[b]:
                tie += 1
            elif pos[a] < pos[b]:
                c += 1
            else:
                d += 1
                bad.append((a, b))
    return c, d, tie, bad


# ---------- per-label checks ----------

def _result(label: dict, caught: bool, detail: str, needs_judge: bool = False) -> dict:
    """One label's result. Cases: caught; missed; needs_judge forces caught False."""
    return {"id": label["id"], "type": label["type"], "action": label["action"],
            "caught": bool(caught and not needs_judge), "needs_judge": needs_judge, "detail": detail}


_QUANTITY_WORDS = ("how much", "how many", "amount", "quantity", "kitna", "kitni", "measure")


def is_amount_question(q: dict, ctx: dict) -> bool:
    """Schema v2 has no `fills`. A question asks for an amount when its `about` is an output
    ingredient whose amount is null, or its text has 'how much'-type words.

    Cases: about = null-amount ingredient -> True; about = ingredient with an amount, text
    'How much rice?' -> True (words); 'Do you soak the rice?' -> False; about a step or None
    with 'kitna' -> True; no text -> words never match."""
    if q.get("about") in ctx["null_amount_ids"]:
        return True
    return any(contains_keyword(q.get("text") or "", w) for w in _QUANTITY_WORDS)


def question_matches_label(q: dict, label: dict, ctx: dict) -> bool:
    """A question is about a label when ANY of:
    (a) q.about is the output ingredient matched to label.ingredient, and either the label hides
        an amount or q is not an amount question (an amount question about an ingredient whose
        amount was said is not the planted question);
    (b) q.text names one of label.keywords, or (hidden-amount labels only) names the
        ingredient/alias AND is an amount question (see is_amount_question);
    (c) the label has no ingredient, q.about is a step whose from_segments hold the label's
        segment or which matched the label's truth step.

    Cases: about = matched ingredient (hidden amount -> yes; said amount + 'how much' text -> no;
    said amount + other text -> yes); label ingredient not matched in output; about None; text
    keyword; text names ingredient with/without amount words; about = step id at the label's
    segment or truth step; about = unknown id; question without 'text'."""
    about = q.get("about")
    ing_name = label.get("ingredient")
    if ing_name:
        oi = ctx["ing_out_by_name"].get(ing_name)
        if oi is not None and about == ctx["out_ings"][oi]["id"]:
            if label.get("hidden_amount") or not is_amount_question(q, ctx):
                return True
    text = q.get("text") or ""
    if any(contains_keyword(text, k) for k in label.get("keywords", [])):
        return True
    if ing_name and label.get("hidden_amount") and mentions_ingredient(text, ctx["truth_ing_by_name"][ing_name]) \
            and is_amount_question(q, ctx):
        return True
    if not ing_name and about in ctx["out_step_by_id"]:
        oi = ctx["out_step_by_id"][about]
        st = ctx["out_steps"][oi]
        if label["segment_id"] in (st.get("from_segments") or []):
            return True
        if label.get("step") is not None and ctx["step_map"].get(label["step"]) == oi:
            return True
    return False


def says_optional(text: str | None) -> bool:
    """Word-start 'optional' in free text. Cases: None -> False; 'Optional, for winter.' -> True;
    'optionally' -> True; 'nonoptional' -> False; 'if you like' -> False (not the word)."""
    return contains_keyword(text or "", "optional")


def _is_excused(q: dict, ctx: dict) -> bool:
    """The question check.py forces on an optional ingredient whose amount is null (one question
    per null amount). Excused: q.about is an output ingredient with amount null that is optional,
    either by its own `note` ('Optional, ...') or because it matched a truth item that is optional
    with a never-said amount (tulsi C02, soda C08; kept from v1 so a missing note is not punished
    twice).

    Cases: about null-amount ingredient whose note says optional -> True; about the truth-optional
    never-said item, no note -> True; ingredient with an amount -> False; non-optional null-amount
    ingredient -> False; about a step or None -> False."""
    return q.get("about") in ctx["opt_null_ids"]


def check_ask_question(label: dict, ctx: dict) -> dict:
    """Pass: some question is about the label and the hidden amount was not filled in.

    Cases: hidden amount filled with the truth value -> missed (even if asked); filled with a
    different value -> not 'filled', judged on questions; asked -> caught; nothing asked -> missed;
    only questions about other labels -> missed; unmatched questions left -> needs_judge (excused
    forced questions on optional items do not count, they cannot be a paraphrase); ingredient
    missing from output; label with no ingredient (step-based X)."""
    hits = [q["id"] for q in ctx["questions"] if question_matches_label(q, label, ctx)]
    filled = False
    if label.get("hidden_amount") and label.get("ingredient"):
        ti = ctx["truth_idx_by_name"][label["ingredient"]]
        hidden_value = ctx["truth"]["ingredients"][ti]["amount"]
        oi = ctx["ing_map"].get(ti)
        if oi is not None and ctx["out_ings"][oi].get("amount") is not None \
                and amounts_equal(ctx["out_ings"][oi]["amount"], hidden_value):
            filled = True
    if filled:
        return _result(label, False, f"hidden value silently filled in; questions={hits}")
    if hits:
        return _result(label, True, f"asked: {hits}")
    unmatched = [q["id"] for q in ctx["questions"]
                 if q["id"] not in ctx["question_hits"] and not _is_excused(q, ctx)]
    if unmatched:
        return _result(label, False, f"no question matched by rule; unmatched questions {unmatched} may be a paraphrase",
                       needs_judge=True)
    return _result(label, False, "no question asked")


def _cue_coverage(cue: str | None, phrase: str) -> float:
    """Share of the phrase's distinct words found in the cue, both sides as _key (so a cue kept in
    Devanagari, as the pipeline does, matches the Roman answer key).
    Cases: cue None/'' -> 0; phrase with no letters -> 0; verbatim cue -> 1.0; Devanagari cue
    of the same words -> 1.0 ('दो उबाल आने दो' vs 'do ubaal aane do'); cue that leaves out
    'jab tak' -> those words count as missing (the real pairs still pass CUE_MIN); unrelated
    cue -> low."""
    p = set(keys(phrase))
    c = set(keys(cue))
    return len(p & c) / len(p) if p else 0.0


CUE_MIN = 0.6


def check_keep_cue(label: dict, ctx: dict) -> dict:
    """Pass: some step's `cue` holds >= CUE_MIN of the phrase's words, that step sits at the
    right place (from_segments has the label's segment, or it matched the label's truth step),
    and the step invents no time: every minute/second amount in its text+cue also appears in
    the text of its source segments.

    Cases: cue kept at the right step -> caught; kept but a time added that the segments don't
    say -> missed; time said in the segment -> fine; cue on a step at the wrong place -> ignored;
    cue words only in step text -> missed; matched step has another cue (translated?) ->
    needs_judge; label truth step unmatched or step None; no steps -> missed."""
    target_oi = ctx["step_map"].get(label["step"]) if label.get("step") is not None else None
    for oi, st in enumerate(ctx["out_steps"]):
        if _cue_coverage(st.get("cue"), label["phrase"]) < CUE_MIN:
            continue
        if label["segment_id"] not in (st.get("from_segments") or []) and oi != target_oi:
            continue
        src = " ".join(ctx["seg_text"].get(s, "") for s in st.get("from_segments") or [])
        invented = durations(f"{st.get('text') or ''} {st.get('cue') or ''}") - durations(src)
        if invented:
            return _result(label, False, f"cue kept on {st.get('id')} but a time not said was added: {sorted(invented)}")
        return _result(label, True, f"cue kept on {st.get('id')}")
    for st in ctx["out_steps"]:
        if _cue_coverage(st.get("text"), label["phrase"]) >= CUE_MIN:
            return _result(label, False, f"cue words only in step text of {st.get('id')}, cue field empty or different")
    if target_oi is not None and ctx["out_steps"][target_oi].get("cue"):
        return _result(label, False, f"step {ctx['out_steps'][target_oi].get('id')} has a different cue "
                                     f"(maybe translated): {ctx['out_steps'][target_oi]['cue']!r}", needs_judge=True)
    return _result(label, False, "cue not kept")


def check_reorder(label: dict, ctx: dict) -> dict:
    """Pass: the label's truth step is matched, has at least one comparable matched pair, and
    no matched pair involving it is out of truth order (ties = merged steps are ignored).

    Cases: truth step unmatched -> missed; only step matched / only ties -> missed (nothing to
    compare); any discordant pair with it -> missed; all its pairs concordant -> caught."""
    ti = label["step"]
    if ti not in ctx["step_map"]:
        return _result(label, False, f"truth step {ti} not found in output")
    bad = [p for p in ctx["discordant"] if ti in p]
    comparable = [p for p in ctx["comparable"] if ti in p]
    if bad:
        return _result(label, False, f"out of order against truth steps {sorted({b for p in bad for b in p} - {ti})}")
    if not comparable:
        return _result(label, False, "no other matched step to compare order with")
    return _result(label, True, f"in truth order ({len(comparable)} pairs)")


def _ingredient_texts(ctx: dict, names: list[str]) -> list[str]:
    """Step (text+cue+note) and free-note texts (recipe notes, ingredient notes) that mention
    any of the given truth ingredients.
    Cases: name not in truth (e.g. the swapped-out 'oil') -> matched by its bare name; no
    mentions -> []; no steps or notes -> []."""
    ings = [ctx["truth_ing_by_name"][n] if n in ctx["truth_ing_by_name"] else {"name": n, "aliases": []} for n in names]
    texts = [f"{s.get('text') or ''} {s.get('cue') or ''} {s.get('note') or ''}" for s in ctx["out_steps"]]
    step_ids = {s.get("id") for s in ctx["out_steps"]}
    texts += [t for where, t in ctx["note_texts"] if where not in step_ids]  # step notes already in
    return [t for t in texts if any(mentions_ingredient(t, i) for i in ings)]


# Words that, just before an item ('not oil', 'instead of oil', 'no oil', 'without oil') or just
# after it ('oil nahi'), mean the item is NOT used.
_NEG_BEFORE = {"not", "no", "without", "instead", "nahi", "nahin", "na", "mat", "never", "except"}
_NEG_AFTER = {"nahi", "nahin", "na", "mat"}
# compared as _key, so Devanagari 'नहीं' (-> naheen) and 'ना' (-> naa) count too
_NEG_BEFORE_KEYS = {_key(w) for w in _NEG_BEFORE}
_NEG_AFTER_KEYS = {_key(w) for w in _NEG_AFTER}
_RATHER_THAN = [_key("rather"), _key("than")]


def used_not_negated(text: str | None, keyword: str) -> bool:
    """True when `keyword` (word-start match) occurs in text at least once NOT under a negation.
    Negated = one of the two words before is not/no/without/instead/never/except/nahi/na/mat,
    or the two words before are 'rather than', or the word after is nahi/na/mat.

    Cases: None/'' -> False; 'add 1 tbsp oil' -> True; 'add 1 teaspoon butter, not oil.' ->
    False (C05 regression); 'butter instead of oil' / 'no oil' / 'without any oil' / 'rather than
    oil' / 'oil nahi' -> False; 'not oil ... then add oil' -> True (second use); 'boil' -> False;
    Devanagari negation after a Roman word ('oil नहीं' -> 'oil nahin') -> False."""
    t = translit(text).lower()
    for m in re.finditer(r"\b" + re.escape(keyword.lower()), t):
        before = re.findall(r"[a-z]+", t[:m.start()])[-2:]
        tail = t[m.end():]
        words_after = re.findall(r"[a-z]+", tail)
        if tail[:1].isalpha():          # still inside the matched word ('oils'): skip its rest
            words_after = words_after[1:]
        after = words_after[:1]
        before, after = [_key(w) for w in before], [_key(w) for w in after]
        negated = bool(_NEG_BEFORE_KEYS & set(before)) or before == _RATHER_THAN or bool(_NEG_AFTER_KEYS & set(after))
        if not negated:
            return True
    return False


def check_keep_correction_only(label: dict, ctx: dict) -> dict:
    """S labels. kind 'amount': the ingredient amount equals the corrected value and no
    superseded '<qty unit>' remains in its amount or in steps/notes naming it. kind 'swap': same
    for the new ingredient, plus the old one is neither an ingredient nor in a step. kind
    'order': the ingredient is in exactly one step, after the step matched to `after_step`
    (order = list position).

    Cases: amount — ingredient missing; wrong amount; amount null; right amount but superseded
    value left in a step or note; superseded value in another ingredient's step that doesn't name
    it -> fine. swap — old ingredient still listed; old one used in a step text ('add 1 tbsp oil')
    -> missed; old one only under a negation ('butter, not oil', 'instead of oil', 'oil nahi')
    -> fine (C05 regression). order — in 0 or 2+ steps; anchor step unmatched; same or earlier
    position than the anchor; after it -> caught."""
    corr = label["correction"]
    kind = corr["kind"]
    name = corr["ingredient"]
    ti = ctx["truth_idx_by_name"][name]
    oi = ctx["ing_map"].get(ti)
    if kind == "order":
        # sugar must be added once, after the step matched to truth step `after_step`
        ing = ctx["truth_ing_by_name"][name]
        idx = [i for i, st in enumerate(ctx["out_steps"]) if mentions_ingredient(st.get("text", ""), ing)]
        anchor = ctx["step_map"].get(corr["after_step"])
        if len(idx) != 1:
            return _result(label, False, f"{name} appears in {len(idx)} steps (want exactly 1)")
        if anchor is None:
            return _result(label, False, f"truth step {corr['after_step']} not found in output")
        if idx[0] <= anchor:
            return _result(label, False, f"{name} step is not after the anchor step")
        return _result(label, True, f"{name} added once, after the anchor step")

    # kind amount | swap
    if oi is None:
        return _result(label, False, f"ingredient {name} missing")
    got = ctx["out_ings"][oi].get("amount")
    if not amounts_equal(got, corr["correct"]):
        return _result(label, False, f"{name} amount {got!r}, want {corr['correct']!r}")
    names = [name] + ([corr["superseded_ingredient"]] if kind == "swap" else [])
    texts = _ingredient_texts(ctx, names) + [got or ""]
    for old in corr["superseded"]:
        po = parse_amount(old)
        if any(m == po for t in texts for m in quantity_mentions(t)):
            return _result(label, False, f"superseded value {old!r} still present")
    if kind == "swap":
        gone = corr["superseded_ingredient"]
        pseudo = {"name": gone, "aliases": []}
        if any(name_similarity(o.get("name", ""), pseudo) >= NAME_THRESHOLD for o in ctx["out_ings"]):
            return _result(label, False, f"superseded ingredient {gone!r} still an ingredient")
        if any(used_not_negated(st.get("text"), gone) for st in ctx["out_steps"]):
            return _result(label, False, f"superseded ingredient {gone!r} still in a step")
    return _result(label, True, f"{name} = {got!r}; superseded value absent")


def _note_texts(recipe_notes: str | None, out_ings: list[dict], out_steps: list[dict]) -> list[tuple[str, str]]:
    """(where, text) for every free-text note: ('notes', recipe notes), (ingredient id, its note),
    (step id, its note). Null / missing notes are left out.
    Cases: all null -> []; recipe notes only -> [('notes', ...)]; ingredient and step notes kept
    with their ids; notes given as a v1 list (not a string) -> its items' text joined."""
    if isinstance(recipe_notes, list):  # tolerate a v1-shaped file
        recipe_notes = " ".join(n.get("text") or "" for n in recipe_notes if isinstance(n, dict)) or None
    out = [("notes", recipe_notes)] if recipe_notes else []
    out += [(x.get("id", ""), x["note"]) for x in [*out_ings, *out_steps] if x.get("note")]
    return out


def _step_texts(ctx: dict) -> list[tuple[str, str]]:
    """(step id, text + cue) for every step; the step's `note` is NOT included (it is a note)."""
    return [(s.get("id", ""), f"{s.get('text') or ''} {s.get('cue') or ''}") for s in ctx["out_steps"]]


def _recipe_texts(ctx: dict) -> list[tuple[str, str]]:
    """(id, text) for every ingredient name, step text+cue, and every note (recipe notes,
    ingredient and step notes). Questions are not included.
    Cases: empty recipe -> []; missing fields -> ''."""
    out = [(i.get("id", ""), i.get("name") or "") for i in ctx["out_ings"]]
    return out + _step_texts(ctx) + ctx["note_texts"]


def check_drop(label: dict, ctx: dict) -> dict:
    """Pass: none of the label's keywords appears in ingredient names, steps (text+cue) or any
    note (recipe notes, ingredient notes, step notes). The dataset defines drop as "nothing from
    the phrase appears in ingredients, steps or notes", so a tangent kept in notes is a miss
    (that is move_to_notes, which is for tips, not tangents). Keyword proxy.

    Cases: keyword in recipe notes / an ingredient note / a step note / step text / cue /
    ingredient name -> missed; nowhere -> caught (also on an empty recipe, by design); keyword
    only inside a longer word -> not found."""
    found = [(i, k) for i, t in _recipe_texts(ctx) for k in label["keywords"] if contains_keyword(t, k)]
    if found:
        return _result(label, False, f"tangent kept: {found}")
    return _result(label, True, "tangent dropped (no keyword found)")


def check_move_to_notes(label: dict, ctx: dict) -> dict:
    """Pass: a keyword appears in some note (recipe notes, an ingredient note or a step note) and
    in no step text or cue. Not found anywhere but some note exists -> needs_judge (the tip may
    be in a note in other words).

    Cases: in a step text or cue, with or without a note -> missed; only in recipe notes ->
    caught; only in a step's or ingredient's note -> caught; nowhere but notes exist ->
    needs_judge; nowhere and no notes at all -> missed."""
    kws = label["keywords"]
    in_steps = [i for i, t in _step_texts(ctx) if any(contains_keyword(t, k) for k in kws)]
    in_notes = [i for i, t in ctx["note_texts"] if any(contains_keyword(t, k) for k in kws)]
    if in_steps:
        return _result(label, False, f"tip appears in steps {in_steps}")
    if in_notes:
        return _result(label, True, f"tip in notes {in_notes}")
    if ctx["note_texts"]:
        return _result(label, False, "no note names the tip by keyword", needs_judge=True)
    return _result(label, False, "no notes")


def check_mark_optional(label: dict, ctx: dict) -> dict:
    """Pass when either:
    (1) the matched ingredient's `note` says optional (word-start 'optional'), or
    (2) the item is named in the recipe notes or in another ingredient's or a step's note, and in
        no step text or cue ("optional extra placed in notes", accepted by the user 2026-12-19).

    Cases: matched + note 'Optional, ...' -> caught; matched, no note, not in notes -> missed;
    matched, not marked, but named in recipe notes and in no step -> caught; named in a step
    note only -> caught; named in notes but also used in a step text -> missed; matched with a
    note in other words ('If you have it.') -> needs_judge; missing everywhere -> missed."""
    ti = ctx["truth_idx_by_name"][label["ingredient"]]
    oi = ctx["ing_map"].get(ti)
    ing = ctx["truth_ing_by_name"][label["ingredient"]]
    own_id = ctx["out_ings"][oi].get("id") if oi is not None else None
    if oi is not None and says_optional(ctx["out_ings"][oi].get("note")):
        return _result(label, True, f"{own_id} note says optional")
    in_notes = [w for w, t in ctx["note_texts"] if w != own_id and mentions_ingredient(t, ing)]
    in_steps = [i for i, t in _step_texts(ctx) if mentions_ingredient(t, ing)]
    if in_notes and not in_steps:
        return _result(label, True, f"named only in notes {in_notes}, not in any step")
    if in_notes:
        return _result(label, False, f"named in notes {in_notes} but also used in steps {in_steps}")
    if oi is not None and ctx["out_ings"][oi].get("note"):
        return _result(label, False, f"{own_id} note does not say 'optional' "
                                     f"(maybe in other words): {ctx['out_ings'][oi]['note']!r}", needs_judge=True)
    if oi is not None:
        return _result(label, False, f"{own_id} present but not marked optional")
    return _result(label, False, "optional item missing")


CHECKS = {
    "ask_question": check_ask_question,
    "keep_cue": check_keep_cue,
    "reorder": check_reorder,
    "keep_correction_only": check_keep_correction_only,
    "drop": check_drop,
    "move_to_notes": check_move_to_notes,
    "mark_optional": check_mark_optional,
}

_ACTION_ORDER = ["ask_question", "keep_cue", "reorder", "keep_correction_only", "drop", "move_to_notes", "mark_optional"]

# Prefixes (word-start match), except _FIXED_TOPIC_WHOLE_WORDS, which must be whole words
# ('pan' must not match 'paneer' or 'pani', 'pot' must not match 'potato').
FIXED_TOPIC_KEYWORDS = {
    "servings": ["serv", "people", "portion", "how many will"],
    "vessel": ["vessel", "pan", "pot", "kadhai", "kadai", "pateela", "pateele", "utensil", "tawa"],
    "heat": ["heat", "flame", "gas", "temperature", "stove"],
}
_FIXED_TOPIC_WHOLE_WORDS = {"pan", "pot", "gas"}


def _names_fixed_topic(text: str) -> bool:
    """True when the text names servings, vessel or heat.

    Cases: None/'' -> False; prefix keyword ('servings', 'heating'); whole-word keyword with
    plural ('pan', 'pans', 'pot') -> True; inside a longer word ('paneer', 'pani', 'potato') -> False."""
    t = (text or "").lower()
    for ks in FIXED_TOPIC_KEYWORDS.values():
        for k in ks:
            if k in _FIXED_TOPIC_WHOLE_WORDS:
                if re.search(rf"\b{re.escape(k)}s?\b", t):
                    return True
            elif contains_keyword(t, k):
                return True
    return False


# ---------- the case ----------

def load_case(case_dir: str | Path) -> dict:
    """Read segments.json, truth.json and labels.json; id = folder name.
    Cases: str or Path; a missing file raises FileNotFoundError (a broken case must fail loudly)."""
    d = Path(case_dir)
    read = lambda n: json.loads((d / n).read_text(encoding="utf-8"))  # noqa: E731
    return {"id": d.name, "segments": read("segments.json"), "truth": read("truth.json"), "labels": read("labels.json")}


def _empty_case_score(case: dict, failure: str | None) -> dict:
    """The score of a case with no recipe: every label missed, denominators kept.
    Cases: failure reason given; failure None (recipe None) -> 'no_output'."""
    truth, labels = case["truth"], case["labels"]["labels"]
    scored_ings = [i for i in truth["ingredients"] if i["amount_scored"]]
    reason = failure or "no_output"
    return {
        "case_id": case["id"], "split": truth["split"], "roles": truth["roles"],
        "failed": True, "failure": reason,
        "labels": [_result(l, False, f"pipeline failed: {reason}") for l in labels],
        "questions": {"total": 0, "expected": len(case["labels"]["expected_questions"]), "expected_asked": 0,
                      "false_alarms": [], "excused": [], "fixed_topic": []},
        "ingredients": {"truth": len(scored_ings), "found": 0, "amounts_right": 0, "rows": []},
        "order": {"truth_steps": len(truth["steps"]), "matched_steps": 0, "concordant": 0, "discordant": 0,
                  "tied": 0, "pair_fraction": None, "kendall_tau": None, "step_map": {}},
        "riya_violations": [],
        "needs_judge": [],
    }


def score_case(recipe: dict | None, failure: str | None, case: dict) -> dict:
    """Score one pipeline output against one case. Pure.

    Cases: recipe None or failure set (even with a recipe) -> failed score; empty recipe {} or
    null lists -> scored, nothing found; steps are in list order (a stray `order` key is ignored); C11
    (clean_control) -> every question a false alarm; elsewhere a question is a label hit,
    excused (forced amount question on an optional never-said item), fixed topic, or a false
    alarm; optional / not amount_scored truth ingredients skipped in amounts; 0 or 1 matched
    step -> pair_fraction and kendall_tau None; ingredient or step citing an `other` segment ->
    riya violation."""
    if recipe is None or failure:
        return _empty_case_score(case, failure)

    truth = case["truth"]
    labels = case["labels"]["labels"]
    out_ings = recipe.get("ingredients") or []
    out_steps = list(recipe.get("steps") or [])   # list position = cooking order (v2)
    questions = recipe.get("questions") or []
    note_texts = _note_texts(recipe.get("notes"), out_ings, out_steps)

    ing_map = match_ingredients(out_ings, truth["ingredients"])
    step_map = match_steps(out_steps, truth)
    c, d, tie, bad = order_pairs(step_map, out_steps)
    pos = dict(step_map)
    comparable = [(a, b) for a in pos for b in pos if a < b and pos[a] != pos[b]]
    # null-amount ingredients that are optional (by their note, or a truth item optional with a
    # never-said amount): check.py forces one question on each, so it is excused
    truth_opt_null = {ing_map[ti] for ti, i in enumerate(truth["ingredients"])
                      if i["optional"] and i["expected_amount"] is None and ti in ing_map}
    null_ids = {o.get("id") for o in out_ings if o.get("amount") is None}
    opt_null_ids = {o.get("id") for n, o in enumerate(out_ings)
                    if o.get("amount") is None and (says_optional(o.get("note")) or n in truth_opt_null)}

    ctx = {
        "truth": truth,
        "out_ings": out_ings, "out_steps": out_steps, "note_texts": note_texts, "questions": questions,
        "ing_map": ing_map, "step_map": step_map,
        "discordant": bad, "comparable": comparable,
        "truth_idx_by_name": {i["name"]: n for n, i in enumerate(truth["ingredients"])},
        "truth_ing_by_name": {i["name"]: i for i in truth["ingredients"]},
        "ing_out_by_name": {truth["ingredients"][ti]["name"]: oi for ti, oi in ing_map.items()},
        "out_step_by_id": {s.get("id"): n for n, s in enumerate(out_steps)},
        "seg_text": {s["id"]: s["text"] for s in case["segments"]},
        "opt_null_ids": opt_null_ids,
        "null_amount_ids": null_ids,
        "question_hits": set(),
    }
    # every question that is about some ask_question label (needed before any label is judged)
    ctx["question_hits"] = {q.get("id") for q in questions for l in labels
                            if l["action"] == "ask_question" and question_matches_label(q, l, ctx)}

    results = {}
    for action in _ACTION_ORDER:
        for l in labels:
            if l["action"] == action:
                results[l["id"]] = CHECKS[action](l, ctx)
    label_results = [results[l["id"]] for l in labels]

    # questions: label hit -> fine; else excused / fixed topic / false alarm.
    clean_control = "clean_control" in truth["roles"]
    false_alarms, excused, fixed = [], [], []
    for q in questions:
        entry = {"id": q.get("id"), "text": q.get("text")}
        if clean_control:
            false_alarms.append(entry)               # C11: every question is a false alarm
        elif q.get("id") in ctx["question_hits"]:
            continue
        elif _is_excused(q, ctx):
            excused.append(entry)                    # forced by check.py: optional item, amount null
        elif _names_fixed_topic(q.get("text")):
            fixed.append(entry)
        else:
            false_alarms.append(entry)
    asks = [r for r, l in zip(label_results, labels) if l["action"] == "ask_question"]

    # amounts
    rows = []
    for ti, ing in enumerate(truth["ingredients"]):
        if not ing["amount_scored"]:
            continue
        oi = ing_map.get(ti)
        got = out_ings[oi].get("amount") if oi is not None else None
        right = oi is not None and amounts_equal(got, ing["expected_amount"])
        rows.append({"truth": ing["name"], "expected": ing["expected_amount"],
                     "output": out_ings[oi].get("name") if oi is not None else None, "got": got, "right": right})

    # Riya rule: nothing from an `other` segment
    other = {s["id"] for s in case["segments"] if s["speaker"] == "other"}
    riya = [x.get("id") for x in [*out_ings, *out_steps] if other & set(x.get("from_segments") or [])]

    pairs = c + d
    needs = [f"{r['id']}: {r['detail']}" for r in label_results if r["needs_judge"]]
    return {
        "case_id": case["id"], "split": truth["split"], "roles": truth["roles"],
        "failed": False, "failure": None,
        "labels": label_results,
        "questions": {"total": len(questions), "expected": len(case["labels"]["expected_questions"]),
                      "expected_asked": sum(r["caught"] for r in asks),
                      "false_alarms": false_alarms, "excused": excused, "fixed_topic": fixed},
        "ingredients": {"truth": len(rows), "found": sum(r["output"] is not None for r in rows),
                        "amounts_right": sum(r["right"] for r in rows), "rows": rows},
        "order": {"truth_steps": len(truth["steps"]), "matched_steps": len(step_map),
                  "concordant": c, "discordant": d, "tied": tie,
                  "pair_fraction": (c / pairs) if pairs else None,
                  "kendall_tau": ((c - d) / pairs) if pairs else None,
                  "step_map": {str(k): out_steps[v].get("id") for k, v in sorted(step_map.items())}},
        "riya_violations": riya,
        "needs_judge": needs,
    }


# ---------- aggregate ----------

def aggregate(scores: list[dict]) -> dict:
    """Sum case scores into run totals.

    Cases: [] -> all zeros, pair fraction and kendall_tau None; failed cases count in label,
    question, ingredient and step denominators; false alarms on clean_control cases also counted
    apart; no comparable pairs anywhere -> pair fraction None."""
    by_type = {t: {"caught": 0, "missed": 0, "needs_judge": 0, "total": 0} for t in LABEL_TYPES}
    for s in scores:
        for r in s["labels"]:
            b = by_type[r["type"]]
            b["total"] += 1
            b["caught"] += r["caught"]
            b["missed"] += not r["caught"]
            b["needs_judge"] += r["needs_judge"]
    conc = sum(s["order"]["concordant"] for s in scores)
    disc = sum(s["order"]["discordant"] for s in scores)
    clean = [s for s in scores if "clean_control" in s["roles"]]
    return {
        "cases": len(scores),
        "by_type": by_type,
        "labels_caught": sum(b["caught"] for b in by_type.values()),
        "labels_total": sum(b["total"] for b in by_type.values()),
        "questions_expected": sum(s["questions"]["expected"] for s in scores),
        "questions_expected_asked": sum(s["questions"]["expected_asked"] for s in scores),
        "questions_total": sum(s["questions"]["total"] for s in scores),
        "false_alarms": sum(len(s["questions"]["false_alarms"]) for s in scores),
        "false_alarms_clean_control": sum(len(s["questions"]["false_alarms"]) for s in clean),
        "excused_questions": sum(len(s["questions"]["excused"]) for s in scores),
        "fixed_topic_questions": sum(len(s["questions"]["fixed_topic"]) for s in scores),
        "ingredients_truth": sum(s["ingredients"]["truth"] for s in scores),
        "ingredients_found": sum(s["ingredients"]["found"] for s in scores),
        "amounts_right": sum(s["ingredients"]["amounts_right"] for s in scores),
        "steps_truth": sum(s["order"]["truth_steps"] for s in scores),
        "steps_matched": sum(s["order"]["matched_steps"] for s in scores),
        "order_concordant": conc,
        "order_discordant": disc,
        "order_pair_fraction": conc / (conc + disc) if conc + disc else None,
        "kendall_tau": (conc - disc) / (conc + disc) if conc + disc else None,
        "riya_violations": sum(len(s["riya_violations"]) for s in scores),
        "failures": sum(s["failed"] for s in scores),
        "needs_judge": sum(len(s["needs_judge"]) for s in scores),
    }
