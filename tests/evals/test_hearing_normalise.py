"""evals/hearing/normalise.py: Devanagari -> Roman, tokens, phonetic key, token match.
No network."""

import pytest

from evals.hearing.normalise import norm_tokens, phonetic_key, to_roman, token_match


@pytest.mark.parametrize("deva, roman", [
    ("अदरक", "adrak"),          # final + medial schwa deleted
    ("नमकीन", "namkin"),
    ("पकाना", "pakana"),        # no schwa in deletable context
    ("समझना", "samajhna"),
    ("थोड़ा सा", "thoda sa"),    # ड़ -> d
    ("डेढ़ कप", "dedh kap"),     # ढ़ -> dh
    ("ज़ीरा", "zira"),
    ("हैं", "hain"),            # anusvara -> n
    ("आंच", "anch"),
    ("कॉफ़ी", "kofi"),           # loan vowel ॉ
    ("न", "na"),                # one akshara keeps its vowel
])
def test_to_roman_devanagari(deva, roman):
    assert to_roman(deva) == roman


def test_to_roman_latin_unchanged_and_mixed_runs():
    assert to_roman("Do cup, phir!") == "Do cup, phir!"
    assert to_roman("Phir अदरक kootke") == "Phir adrak kootke"
    assert to_roman("") == ""


def test_to_roman_digits_and_danda():
    assert norm_tokens("२ कप।") == ["2", "kap"]


def test_to_roman_rejects_non_str():
    with pytest.raises(TypeError):
        to_roman(None)


def test_norm_tokens():
    assert norm_tokens("Do cup, phir!") == ["do", "cup", "phir"]
    assert norm_tokens("don't aadha-aadha") == ["dont", "aadha", "aadha"]
    assert norm_tokens("1.5 cup, 1,000 g ½") == ["1.5", "cup", "1000", "g", "0.5"]
    assert norm_tokens("dāl") == ["dal"]
    assert norm_tokens("?!") == []


@pytest.mark.parametrize("a, b", [
    ("jeera", "zeera"), ("jeera", "jira"), ("phir", "fir"), ("paani", "pani"),
    ("chammach", "chamach"), ("dhakkan", "dhakan"), ("chhota", "chota"), ("thoda", "thodaa"),
    ("wala", "vala"), ("hain", "hai"), ("nahin", "nahi"), ("mein", "me"),
    ("kootke", "kutke"), ("2", "do"), ("two", "do"), ("1.5", "dedh"),
])
def test_spelling_variants_share_a_key(a, b):
    assert phonetic_key(a) == phonetic_key(b)
    assert token_match(a, b)


@pytest.mark.parametrize("a, b", [
    ("dal", "dil"), ("do", "de"), ("garam", "gram"), ("tel", "til"), ("karna", "karta"),
    ("pakao", "pakai"), ("namak", "nimbu"), ("ek", "do"), ("3", "3.5"),
])
def test_different_words_do_not_collide(a, b):
    assert not token_match(a, b)


def test_edit_tolerance_only_for_long_tokens():
    assert token_match("adarak", "adrak")          # 6 vs 5 letters, distance 1
    assert token_match("tamaatar", "tamatur")      # keys tamatar / tamatur
    assert not token_match("", "")
    assert not token_match("!", "dal")


def test_devanagari_variant_matches_roman():
    assert token_match("ज़ीरा", "jeera")
    assert token_match("अदरक", "adarak")
    assert token_match("हल्दी", "haldi")
