"""Parse Andaaz-Se-Test-Clips.md and re-run its script checks (section 10.1).

The .md file is the single source of truth: voices, scripts, labels and packs are read from it,
never copied into code. Run:  python evals/dataset/clips.py
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from common import SPEC

TAG_RE = re.compile(r"<[^>]+>")
CLIP_RE = re.compile(r"^### (C\d{2}): (.+?), (brisk|chatty)\b")
VOICE_RE = re.compile(r"^### Voice \d+: (\w+)")
LABEL_ROW_RE = re.compile(r"^\| T\d+ \|")
COVERAGE_ROW_RE = re.compile(r"^\| (C\d{2}) \|")
TYPES = ["U", "F", "O", "S", "N", "X"]
ALLOWED_TAGS = {"<short pause>", "<chuckle>"}
SPEAKERS = {"Dadi", "Riya"}
EXPECTED_CLIPS = 12
WORD_TARGET = {"brisk": (150, 170), "chatty": (135, 155)}


@dataclass
class Turn:
    id: str
    speaker: str
    style: str
    text: str

    @property
    def words(self) -> int:
        return spoken_words(self.text)


@dataclass
class Label:
    turn: str
    phrase: str
    type: str
    hides: str
    handling: str


@dataclass
class Clip:
    id: str
    dish: str
    variant: str
    pack: set[str] = field(default_factory=set)
    yield_: str = ""
    turns: list[Turn] = field(default_factory=list)
    labels: list[Label] = field(default_factory=list)
    expected_questions: str = ""
    solo: bool = False  # "- Speakers: Dadi only" in the clip header: no Riya lines
    truth_ingredients: str = ""  # raw "- Ingredients:" line under **Truth**
    truth_steps: str = ""        # raw "- Steps:" line under **Truth**

    @property
    def words(self) -> int:
        return sum(t.words for t in self.turns)


@dataclass
class Voice:
    name: str
    fields: dict[str, str] = field(default_factory=dict)  # display_name, gender, language_code, Prompt


def spoken_words(text: str) -> int:
    return len(TAG_RE.sub(" ", text).split())


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def parse_turn(line: str) -> Turn:
    parts = [p.strip() for p in line.split("|", 3)]
    if len(parts) != 4:
        raise ValueError(f"bad script line (need 'turn | speaker | style | text'): {line!r}")
    return Turn(*parts)


def parse_spec(path: Path = SPEC):
    """Return (voices, clips, coverage, doc_check_table) parsed from the spec .md.

    Cases: clip section -> Clip; voice section -> Voice; code fence inside a clip's Script -> turns;
    code fence elsewhere (python examples) -> ignored; '## ' heading -> closes any open clip/voice;
    malformed script line -> ValueError naming the line.
    """
    voices: dict[str, Voice] = {}
    clips: list[Clip] = []
    coverage: dict[str, set[str]] = {}
    doc_checks: dict[str, dict[str, int]] = {}
    clip = voice = None
    mode = section = None
    in_code = False

    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.rstrip()
        if line.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            if clip and mode == "script" and line.strip():
                clip.turns.append(parse_turn(line))
            continue
        if line.startswith("## "):
            clip = voice = mode = None
            section = line
            continue
        if m := VOICE_RE.match(line):
            voice = voices.setdefault(m.group(1), Voice(m.group(1)))
            continue
        if m := CLIP_RE.match(line):
            clip = Clip(id=m.group(1), dish=m.group(2), variant=m.group(3))
            clips.append(clip)
            mode = None
            continue
        if line.startswith("### "):
            clip = voice = mode = None
            continue

        if voice and line.startswith("| ") and not line.startswith("| Field") and not line.startswith("|---"):
            cells = _cells(line)
            if len(cells) == 2:
                voice.fields[cells[0]] = cells[1]
        elif clip:
            if line.startswith("- Pack:"):
                value = line.split(":", 1)[1].strip()
                clip.pack = set() if value.lower() == "none" else {t.strip() for t in value.split(",")}
            elif line.startswith("- Speakers:"):
                clip.solo = "only" in line.lower()
            elif line.startswith("- Ingredients:"):
                clip.truth_ingredients = line.split(":", 1)[1].strip()
            elif line.startswith("- Steps:"):
                clip.truth_steps = line.split(":", 1)[1].strip()
            elif line.startswith("- Yield:"):
                clip.yield_ = line.split(":", 1)[1].strip()
            elif line == "**Script**":
                mode = "script"
            elif line == "**Labels**":
                mode = "labels"
            elif line.startswith("**Expected questions:**"):
                clip.expected_questions = line.split("**", 2)[2].strip()
            elif mode == "labels" and LABEL_ROW_RE.match(line):
                c = _cells(line)
                clip.labels.append(Label(c[0], c[1], c[2], c[3], c[4]))
        elif section and section.startswith("## 8.") and COVERAGE_ROW_RE.match(line):
            c = _cells(line)
            coverage[c[0]] = {t for t, mark in zip(TYPES, c[3:9]) if mark}
        elif section and section.startswith("## 10.") and COVERAGE_ROW_RE.match(line):
            c = _cells(line)
            doc_checks[c[0]] = {"turns": int(c[2]), "riya": int(c[3]), "words": int(c[4])}

    return voices, clips, coverage, doc_checks


def check_clip(clip: Clip, coverage: dict[str, set[str]]) -> list[str]:
    """Return the list of failures for one clip (empty = pass). Mirrors spec section 10.1."""
    fails = []
    ids = [t.id for t in clip.turns]
    if ids != [f"T{i}" for i in range(1, len(ids) + 1)]:
        fails.append(f"turn ids not T1..Tn: {ids}")
    for t in clip.turns:
        if t.speaker not in SPEAKERS:
            fails.append(f"{t.id}: unknown speaker {t.speaker!r}")
        if len(t.style.replace(",", " ").split()) > 5:
            fails.append(f"{t.id}: style over 5 words")
        for tag in TAG_RE.findall(t.text):
            if tag not in ALLOWED_TAGS:
                fails.append(f"{t.id}: tag {tag} not allowed")
    riya = sum(t.speaker == "Riya" for t in clip.turns)
    want = 0 if clip.solo else 3
    if riya != want:
        fails.append(f"Riya has {riya} lines, need {want}{' (Dadi-only clip)' if clip.solo else ''}")
    lo, hi = WORD_TARGET[clip.variant]
    if not lo <= clip.words <= hi:
        fails.append(f"{clip.words} words, target {lo}-{hi}")
    by_id = {t.id: t for t in clip.turns}
    for lb in clip.labels:
        t = by_id.get(lb.turn)
        if t is None:
            fails.append(f"label on missing turn {lb.turn}")
        elif lb.phrase not in t.text:
            fails.append(f"{lb.turn}: phrase not found: {lb.phrase!r}")
        elif t.speaker != "Dadi":
            fails.append(f"{lb.turn}: label on a {t.speaker} turn")
    types = {lb.type for lb in clip.labels}
    if types != clip.pack:
        fails.append(f"label types {sorted(types)} != pack {sorted(clip.pack)}")
    if clip.id in coverage and coverage[clip.id] != clip.pack:
        fails.append(f"coverage table {sorted(coverage[clip.id])} != pack {sorted(clip.pack)}")
    return fails


def load():
    """Parse the spec and fail loudly if anything structural is missing."""
    voices, clips, coverage, doc_checks = parse_spec()
    if len(clips) != EXPECTED_CLIPS:
        raise SystemExit(f"expected {EXPECTED_CLIPS} clips in {SPEC.name}, found {len(clips)}")
    if [c.id for c in clips] != [f"C{i:02d}" for i in range(1, EXPECTED_CLIPS + 1)]:
        raise SystemExit(f"clip IDs must run C01..C{EXPECTED_CLIPS:02d} in order")
    for name in ("Dadi", "Riya"):
        if name not in voices or "Prompt" not in voices[name].fields:
            raise SystemExit(f"voice {name} or its Prompt row is missing in {SPEC.name}")
    return voices, clips, coverage, doc_checks


def main() -> int:
    voices, clips, coverage, doc_checks = load()
    print(f"{'Clip':5} {'Variant':7} {'Turns':>5} {'Riya':>4} {'Words':>5} {'Target':>8} {'Labels':>6}  Result")
    failed = 0
    for c in clips:
        fails = check_clip(c, coverage)
        doc = doc_checks.get(c.id)
        if doc and (doc["turns"], doc["words"]) != (len(c.turns), c.words):
            fails.append(f"doc table says {doc['turns']} turns/{doc['words']} words")
        lo, hi = WORD_TARGET[c.variant]
        riya = sum(t.speaker == "Riya" for t in c.turns)
        print(f"{c.id:5} {c.variant:7} {len(c.turns):>5} {riya:>4} {c.words:>5} {f'{lo}-{hi}':>8} "
              f"{len(c.labels):>6}  {'Pass' if not fails else 'FAIL'}")
        for f in fails:
            print(f"        - {f}")
        failed += bool(fails)
    print(f"\n{len(clips) - failed}/{len(clips)} clips pass. Voices: {', '.join(voices)}.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
