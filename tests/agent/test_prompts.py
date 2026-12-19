"""Tests for agent/prompts/extract.py: how segments are rendered for the model."""
from agent.prompts.extract import build_user_message, render_segments
from agent.schema import Segment

ONE = Segment(id=1, speaker="main", start=0, end=6.1, text="Pehle dedh cup paani chadha do.")
TWO = Segment(id=2, speaker="other", start=6.4, end=8.0, text="Dadi, adrak kitni?")
LOW = Segment(id=3, speaker="main", start=12.4, end=19.8, text="Ab adrak kootke daal do.",
              low_confidence_words=["kootke", "adrak"])


def test_render_no_segments_is_empty():
    assert render_segments([]) == ""


def test_render_one_segment():
    assert render_segments([ONE]) == "[1] main 0.0-6.1: Pehle dedh cup paani chadha do."


def test_render_many_segments_one_line_each_in_order():
    assert render_segments([ONE, TWO]) == (
        "[1] main 0.0-6.1: Pehle dedh cup paani chadha do.\n"
        "[2] other 6.4-8.0: Dadi, adrak kitni?"
    )


def test_render_low_confidence_suffix():
    assert render_segments([LOW]) == (
        "[3] main 12.4-19.8: Ab adrak kootke daal do.  (low confidence: kootke, adrak)"
    )


def test_user_message_without_previous_error():
    assert build_user_message([ONE]) == "Segments:\n[1] main 0.0-6.1: Pehle dedh cup paani chadha do."
    assert build_user_message([ONE], previous_error="") == build_user_message([ONE])


def test_user_message_with_previous_error():
    text = build_user_message([ONE], previous_error="i2 has no amount and 0 questions about it (need 1)")
    assert text.startswith("Segments:\n[1] main")
    assert "rejected" in text
    assert text.endswith("i2 has no amount and 0 questions about it (need 1)")


def test_user_message_no_segments():
    assert build_user_message([]) == "Segments:\n"


def test_prompt_drops_family_stories_even_from_notes():
    # user decision 2026-12-19: tangents (family stories) are dropped, never kept in notes
    from agent.prompts.extract import EXTRACT_PROMPT
    assert "family stories" in EXTRACT_PROMPT and "not even in notes" in EXTRACT_PROMPT


def test_prompt_keeps_title_and_cues_in_original_language_and_script():
    # user decision 2026-12-19: title and cues stay in the transcript's language and script
    from agent.prompts.extract import EXTRACT_PROMPT
    assert "original language and script" in EXTRACT_PROMPT
    assert "never translate or transliterate" in EXTRACT_PROMPT
    assert "written in Roman letters." not in EXTRACT_PROMPT  # Fish writes Hindi in Devanagari


def test_prompt_asks_for_amounts_in_digits_and_english_units():
    # regression 2026-12-19 samples: "original script" leaked into amounts ("डेढ़ कप" instead of "1.5 cups")
    from agent.prompts.extract import EXTRACT_PROMPT
    assert "in digits and" in EXTRACT_PROMPT and '"1.5 cups"' in EXTRACT_PROMPT
