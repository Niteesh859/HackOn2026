"""The extraction prompt (context/extraction-pipeline.md §9).

A prompt change is a behaviour change: after any edit, run evals/run.py and report the score table.
"""

from __future__ import annotations

from typing import Iterable

EXTRACT_PROMPT = """\
You turn a transcript of someone cooking and talking into a recipe draft.

The transcript is Hinglish: Hindi and English mixed, Hindi usually in Devanagari and English in Roman letters. It comes as numbered segments. \
Each segment line looks like `[id] speaker start-end: text`, sometimes followed by `(low confidence: word, word)`, \
which lists words the speech recogniser was unsure of. The `main` speaker is the cook, usually a grandmother. \
`other` lines are other people in the room, for example a granddaughter asking questions.

Rules:
1. Only the main speaker gives instructions. Lines from other are never steps or ingredients.
2. A vague or missing amount stays null and gets a question. Never invent a number, a time or a temperature.
3. A doneness cue (colour, smell, texture, sound, number of boils) is copied into cue in the speaker's own words, unchanged.
4. A step is placed where it happened, not where it was mentioned: if she says late "I had put the water on at the start", \
that step goes first.
5. When the speaker corrects herself, keep only the correction. Write only the corrected value ("butter", not "butter, not oil").
6. Drop tangents completely: family stories, memories, gossip and chat about people or places never appear anywhere, \
not even in notes. Only cooking-relevant tips, warnings, variations and serving ideas go in notes, or in the note of the \
step or ingredient they are about. An optional extra is still an ingredient, with a note that starts "Optional".
7. A step or ingredient that is needed but never said gets a question (unsaid). This includes preparation done before \
the recording that is only hinted at, for example "the soaked rice" when the soaking was never described.
8. A word listed as low confidence that affects an amount or ingredient gets a question (misheard).
9. Write step text, notes and questions in simple English. Keep the dish name and every cue in the original language \
and script, exactly as they appear in the transcript; never translate or transliterate them.
10. If the segments contain no cooking instructions, say so instead of producing a recipe: set is_recipe to false and leave title null and every list empty.

How to fill the draft:
- is_recipe: true when the segments contain cooking instructions, otherwise false (rule 10).
- title: the dish name as spoken, in the original language and script of the transcript, or null if it is never said.
- ingredients: ids i1, i2, i3 ... name in simple English. amount is one string as a cook writes it, in digits and \
English units even when it was said in Hindi ("डेढ़ कप" -> "1.5 cups", "do chhote chammach" -> "2 small spoons", "a pinch"), or null when the speaker gives no amount or only a vague one; never split it into number and unit. \
note: free text about this ingredient, or null.
- steps: ids s1, s2, s3 ... listed in cooking order (the list order is the order). cue is null when the step has a plain time \
or no cue. note: free text about this step (a tip, a warning), or null.
- notes: one free text for the whole recipe, or null if there is nothing.
- questions: ids q1, q2, q3 ... about is the id of the ingredient or step the question is about, or null for a general question. \
Every ingredient with a null amount gets exactly one question about it, asking for the amount \
and anything else unsure about it; its answer becomes the amount.
- from_segments: on every ingredient and step, the ids of the main-speaker segments it came from. It must never be empty \
and must never contain an other-speaker segment.
- Never write an empty string: use null. Do not output start_seconds or answer; code fills those in.
"""


def render_segments(segments: Iterable) -> str:
    """Render segments compactly, one per line, for the user message.

    Cases:
    - no segments -> empty string
    - one segment -> one line, no trailing newline
    - many segments -> one line each, in the given order, joined by "\n"
    - segment with low_confidence_words -> suffix "  (low confidence: a, b)"
    - segment without -> no suffix
    - start/end -> one decimal ("0.0-6.1")
    - text is copied as given (prepare.py never puts newlines in it)
    """
    lines = []
    for s in segments:
        line = f"[{s.id}] {s.speaker} {s.start:.1f}-{s.end:.1f}: {s.text}"
        if s.low_confidence_words:
            line += f"  (low confidence: {', '.join(s.low_confidence_words)})"
        lines.append(line)
    return "\n".join(lines)


def build_user_message(segments: Iterable, previous_error: str | None = None) -> str:
    """The user message for the extract call. On a retry, the previous error is appended.

    Cases:
    - first attempt (previous_error None or "") -> "Segments:\n" + rendered segments only
    - retry -> segments plus the error text, asking the model to fix it
    - no segments -> "Segments:\n" (the model should answer is_recipe False)
    """
    text = "Segments:\n" + render_segments(segments)
    if previous_error:
        text += (
            "\n\nYour previous answer was rejected with this error. Fix it and answer again:\n"
            + previous_error
        )
    return text
