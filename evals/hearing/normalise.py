"""Text normalisation for the hearing eval: Devanagari -> Roman, tokens, a loose
phonetic key for Hinglish spelling variation, and a fuzzy token match.

Pure: no I/O, no network. Transliteration uses `indic-transliteration` (pinned in
evals/requirements.txt) for the letter mapping, plus two things it does not do for Hindi:
schwa deletion (अदरक -> "adrak", not Sanskrit "adaraka") and a post-map from ITRANS to
everyday Hinglish spelling (ड़ -> "d", ं -> "n", long vowels -> single letters).
"""

from __future__ import annotations

import re
import unicodedata

from indic_transliteration import sanscript

# ---------- Devanagari -> Roman ----------

# Letters and signs only: danda, double danda and Devanagari digits are handled apart.
_DEVA_RUN = re.compile(r"[\u0900-\u0963\u0971-\u097F]+")
_DEVA_OTHER = str.maketrans({"\u0964": " ", "\u0965": " ", **{chr(0x0966 + d): str(d) for d in range(10)}})

# English loan vowels that ITRANS does not map: treat them as the nearest Hindi vowel.
_PRE_MAP = {"\u0949": "\u094B", "\u0911": "\u0913", "\u0945": "\u0947", "\u090D": "\u090F"}  # ॉ->ो ऑ->ओ ॅ->े ऍ->ए

_VIRAMA = "\u094D"
_NUKTA = "\u093C"
_NASAL_MARKS = "\u0900\u0901\u0902\u0903"  # candrabindu variants, anusvara, visarga


def _is_consonant(ch: str) -> bool:
    return "\u0915" <= ch <= "\u0939" or "\u0958" <= ch <= "\u095F" or ch in "\u0978\u0979\u097A\u097B\u097C\u097D\u097E\u097F"


def _is_matra(ch: str) -> bool:
    return "\u093E" <= ch <= "\u094C" or ch in "\u0962\u0963\u094E\u094F\u0955\u0956\u0957"


def _is_vowel_letter(ch: str) -> bool:
    return "\u0904" <= ch <= "\u0914" or ch in "\u0960\u0961\u0972\u0973\u0974\u0975\u0976\u0977"


# ITRANS -> Hinglish, applied in order (case-sensitive, before lowercasing).
_POST_MAP = [
    (".Dh", "dh"), (".D", "d"),       # ढ़ ड़: Hinglish writes "dedh", "thoda"
    ("kSh", "ksh"), ("j~n", "gy"),    # क्ष ज्ञ
    ("~N", "n"), ("~n", "n"), (".N", "n"), ("M", "n"),  # ङ ञ, candrabindu, anusvara
    ("RRi", "ri"), ("RRI", "ri"), ("LLi", "li"),
    ("Sh", "sh"), ("Ch", "chh"), ("K", "kh"), ("G", "gh"),
    ("A", "a"), ("I", "i"), ("U", "u"),
    ("T", "t"), ("D", "d"), ("N", "n"), ("L", "l"), ("H", "h"),
    (".a", ""), (".c", ""), ("|", " "), ("OM", "om"),
]


def _delete_schwas(word: str) -> str:
    """Make Hindi schwa deletion explicit by adding viramas, so ITRANS gives "adrak".

    Rules (a simplified Narasimhan et al. 2004): (1) the word-final inherent "a" is
    dropped when the word has more than one vowel; (2) then, right to left, an inherent
    "a" in the context V C _ C V is dropped. A schwa carrying a nasal mark (ं ँ ः) is
    never dropped.

    Cases:
    - one-akshara word ("न") -> unchanged ("na")
    - "अदरक" -> "अद्रक्" ; "नमकीन" -> "नम्कीन्" ; "पकाना" unchanged (no schwa in context)
    - consonant with explicit virama, matras, independent vowels -> kept as written
    - stray marks (nukta or matra with no consonant) -> kept as written
    """
    units: list[list] = []  # ["C", text] or ["V", text, is_schwa]
    i = 0
    while i < len(word):
        ch = word[i]
        if _is_consonant(ch):
            text = ch
            i += 1
            if i < len(word) and word[i] == _NUKTA:
                text += word[i]
                i += 1
            units.append(["C", text])
            if i < len(word) and word[i] == _VIRAMA:
                i += 1
                continue
            vowel = ""
            if i < len(word) and _is_matra(word[i]):
                vowel = word[i]
                i += 1
            marks = ""
            while i < len(word) and word[i] in _NASAL_MARKS:
                marks += word[i]
                i += 1
            units.append(["V", vowel + marks, vowel == "", marks != ""])
            continue
        if _is_vowel_letter(ch):
            text = ch
            i += 1
            while i < len(word) and word[i] in _NASAL_MARKS:
                text += word[i]
                i += 1
            units.append(["V", text, False, False])
            continue
        units.append(["X", ch])  # anything else: kept verbatim, breaks contexts
        i += 1

    def deletable(k: int) -> bool:
        u = units[k]
        return u[0] == "V" and u[2] and not u[3]

    vowels = sum(1 for u in units if u[0] == "V")
    if units and vowels > 1 and deletable(len(units) - 1):
        units.pop()
    k = len(units) - 1
    while k >= 0:
        if (
            deletable(k)
            and k >= 2 and units[k - 1][0] == "C" and units[k - 2][0] == "V"
            and k + 2 < len(units) and units[k + 1][0] == "C" and units[k + 2][0] == "V"
        ):
            units.pop(k)
        k -= 1

    out = []
    for n, u in enumerate(units):
        if u[0] == "C":
            out.append(u[1])
            nxt = units[n + 1] if n + 1 < len(units) else None
            if nxt is None or nxt[0] != "V":
                out.append(_VIRAMA)
        else:
            out.append(u[1])
    return "".join(out)


def _deva_word_to_roman(word: str) -> str:
    for a, b in _PRE_MAP.items():
        word = word.replace(a, b)
    itrans = sanscript.transliterate(_delete_schwas(word), sanscript.DEVANAGARI, sanscript.ITRANS)
    for a, b in _POST_MAP:
        itrans = itrans.replace(a, b)
    return itrans.lower()


def to_roman(text: str) -> str:
    """Devanagari -> everyday Hinglish Roman; every other script passes through unchanged.

    Cases:
    - "" -> ""
    - Latin only ("Do cup") -> unchanged, case kept
    - Devanagari word ("अदरक") -> "adrak" (schwa deleted, lowercase)
    - mixed ("Phir अदरक kootke") -> each Devanagari run converted, the rest kept
    - nukta letters: ड़ -> "d", ढ़ -> "dh", ज़ -> "z", फ़ -> "f", क़ -> "q"
    - anusvara/candrabindu -> "n" ("हैं" -> "hain", "आंच" -> "anch")
    - English loan vowels ॉ ऑ ॅ ऍ -> o/e ("कॉफ़ी" -> "kofi")
    - Devanagari digits -> ASCII digits; danda "।" -> space
    - not a str -> TypeError
    """
    if not isinstance(text, str):
        raise TypeError(f"to_roman needs a str, got {type(text).__name__}")
    return _DEVA_RUN.sub(lambda m: _deva_word_to_roman(m.group(0)), text).translate(_DEVA_OTHER)


# ---------- tokens ----------

_TOKEN = re.compile(r"\d+(?:\.\d+)?|[a-z]+")
_FRACTIONS = {"½": " 0.5 ", "¼": " 0.25 ", "¾": " 0.75 "}


def norm_tokens(text: str) -> list[str]:
    """Lowercase, Devanagari -> Roman, strip punctuation and accents, split into tokens.

    Cases:
    - "" or only punctuation -> []
    - "Do cup, phir!" -> ["do", "cup", "phir"]
    - apostrophes are removed, not split ("don't" -> "dont")
    - hyphen, slash and other punctuation split ("aadha-aadha" -> ["aadha", "aadha"])
    - decimals kept whole ("1.5" -> ["1.5"]); "1,000" -> ["1000"]; "½" -> ["0.5"]
    - accented Latin ("dāl") -> accents dropped ("dal")
    - Devanagari -> transliterated first (to_roman)
    - not a str -> TypeError
    """
    if not isinstance(text, str):
        raise TypeError(f"norm_tokens needs a str, got {type(text).__name__}")
    text = to_roman(text)
    for a, b in _FRACTIONS.items():
        text = text.replace(a, b)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).lower()
    text = re.sub(r"['’`]", "", text)
    text = re.sub(r"(?<=\d),(?=\d)", "", text)
    return _TOKEN.findall(text)


# ---------- phonetic key ----------

# Numerals and English number words -> the Hinglish word, so "2", "two", "do" share a key.
_NUMBERS = {
    "1": "ek", "one": "ek", "2": "do", "two": "do", "3": "teen", "three": "teen",
    "4": "char", "four": "char", "5": "paanch", "five": "paanch", "6": "chhe", "six": "chhe",
    "7": "saat", "seven": "saat", "8": "aath", "eight": "aath", "9": "nau", "nine": "nau",
    "10": "das", "ten": "das", "0.5": "aadha", "half": "aadha", "1.5": "dedh", "2.5": "dhai",
}

_CONSONANTS = "bcdfgjklmnpqrstvxy"


def phonetic_key(token: str) -> str:
    """A loose key that is equal for common Hinglish spellings of the same word.

    Rules, applied in this order:
    1. numbers: "2"/"two" -> "do", "1.5" -> "dedh", "half"/"0.5" -> "aadha" (table above)
    2. lowercase; keep only a-z and digits
    3. "ck" -> "k", "q" -> "k", "x" -> "ks", "c" not before "h" -> "k" (cup = kup)
    4. "ph" -> "f", "w" -> "v", "z" -> "j" (phir = fir, wala = vala, zeera = jeera)
    5. "ee" -> "i", "oo" -> "u" (jeera = jira, kootke = kutke)
    6. "h" after a consonant is dropped (aspiration: thoda = toda, chhota = chota = cota,
       dhakkan = dakkan, shakkar = sakkar); a leading "h" or "h" after a vowel stays (pehle)
    7. runs of one letter collapse (paani = pani, chammach = chamach, dhakkan = dakan)
    8. trailing nasal: "ein" at the end -> "e" (mein = me, dalein = dale); else a final "n"
       after i/e/o/u is dropped when the key has >= 4 letters (hain = hai, nahin = nahi)

    Kept apart on purpose: a/i/e/o/u stay distinct (dal != dil, do != de), length is kept
    (garam != gram), no "s"/"sh" or "d"/"r" folding beyond rule 6.

    Cases:
    - "" or only punctuation -> ""
    - numeral not in the table ("250", "3.5") -> the numeral itself, dot kept
    - Devanagari -> pass it through to_roman first (norm_tokens does); here it is dropped
    """
    t = token.lower().strip()
    t = _NUMBERS.get(t, t)
    if re.fullmatch(r"\d+(?:\.\d+)?", t):
        return t
    t = re.sub(r"[^a-z0-9]", "", t)
    t = t.replace("ck", "k").replace("q", "k").replace("x", "ks")
    t = re.sub(r"c(?!h)", "k", t)
    t = t.replace("ph", "f").replace("w", "v").replace("z", "j")
    t = t.replace("ee", "i").replace("oo", "u")
    t = re.sub(rf"(?<=[{_CONSONANTS}])h+", "", t)
    t = re.sub(r"(.)\1+", r"\1", t)
    if t.endswith("ein") and len(t) >= 4:
        t = t[:-2]
    elif len(t) >= 4 and t[-1] == "n" and t[-2] in "ieou":
        t = t[:-1]
    return t


def _edit_distance(a: str, b: str, cap: int) -> int:
    """Levenshtein distance, stopping early once it exceeds `cap` (returns cap + 1)."""
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
        if min(cur) > cap:
            return cap + 1
        prev = cur
    return prev[-1]


def keys_match(ka: str, kb: str) -> bool:
    """Compare two phonetic keys (see token_match for the tolerance)."""
    if not ka or not kb:
        return False
    if ka == kb:
        return True
    short, long_ = sorted((len(ka), len(kb)))
    if short >= 9:
        return _edit_distance(ka, kb, 2) <= 2
    if short >= 5 and long_ >= 6:
        return _edit_distance(ka, kb, 1) <= 1
    return False


def token_match(a: str, b: str) -> bool:
    """True if two tokens are the same word up to Hinglish spelling.

    Equal phonetic keys match. Tolerance for longer keys only: edit distance <= 1 when the
    shorter key has >= 5 letters and the longer >= 6 (adrak = adarak); <= 2 when the
    shorter has >= 9. Short keys must be equal, so dal/dil, do/de, garam/gram stay apart.

    Cases:
    - either token empty (or only punctuation) -> False
    - Devanagari token -> transliterated with to_roman first
    - numerals vs number words ("2" vs "do") -> True
    """
    return keys_match(phonetic_key(to_roman(a)), phonetic_key(to_roman(b)))
