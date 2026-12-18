"""A 'perfect' recipe file built from a case's truth, for `python -m evals.run --fake`.

It is what an ideal engine would return given the labels: hidden amounts are null and get
a question, cues are copied verbatim, made-up '(about N minutes)' times are left out, tips
go to notes, tangents are absent. Used to test the scorer end to end without a model.
"""

from __future__ import annotations

import re

from agent.schema import RecipeFile

_ABOUT_TIME = re.compile(r"\s*\(?\babout \d+(?:\.\d+)? (?:minutes?|seconds?)\)?", re.I)


def fake_recipe(case: dict) -> dict:
    """The RecipeFile (as a dict) an ideal engine would return for `case` (see load_case).

    Cases:
    - steps: truth text and order; from_segments = the step's annotated (main) segments;
      a keep_cue step gets the label phrase as cue and loses "(about N minutes)"
    - ingredient amount = expected_amount (null when hidden or unsaid); certain = amount not null
    - ingredient from_segments: first truth step naming it (name or alias), else its first
      label's segment, else the first main segment; always main segments
    - solo clip (no `other` segments) -> same; nothing cites an `other` segment anyway
    - move_to_notes labels -> one note each; drop / tangent labels -> nothing
    - ask_question: hidden amount -> fills amount about the ingredient; else about the step
      (fills note), else about the ingredient or null (fills note)
    - every null amount without a question gets one "How much <name>?" amount question
      (check.py rule: exactly one per null amount; optional items too)
    - clip with no labels (C11) -> no notes, no questions
    - no main segment at all -> ValueError
    - two hidden-amount ask_question labels on one ingredient -> two amount questions,
      which check.py would refuse; not handled (none in v1)
    """
    truth, labels = case["truth"], case["labels"]["labels"]
    seg_start = {s["id"]: s["start"] for s in case["segments"]}
    first_main = next((s["id"] for s in case["segments"] if s["speaker"] == "main"), None)
    if first_main is None:
        raise ValueError(f"{case['id']}: no main-speaker segment")

    cue_for_step = {l["step"]: l["phrase"] for l in labels if l["action"] == "keep_cue"}
    steps = []
    for st in truth["steps"]:
        text = st["text"]
        if st["index"] in cue_for_step:
            text = _ABOUT_TIME.sub("", text).strip()
        steps.append({
            "id": f"s{st['index'] + 1}", "order": st["index"] + 1, "text": text,
            "cue": cue_for_step.get(st["index"]), "from_segments": st["segments"],
            "start_seconds": min(seg_start[s] for s in st["segments"]),
        })

    ingredients = []
    for n, ing in enumerate(truth["ingredients"], start=1):
        label_segs = [l["segment_id"] for l in labels if l.get("ingredient") == ing["name"]]
        step_segs = [st["segments"] for st in truth["steps"]
                     if ing["name"] in st["text"] or any(a in st["text"] for a in ing["aliases"])]
        segs = step_segs[0] if step_segs else (label_segs[:1] or [first_main])
        amount = ing["expected_amount"]
        ingredients.append({
            "id": f"i{n}", "name": ing["name"], "amount": amount, "optional": ing["optional"],
            "certain": amount is not None, "from_segments": segs,
        })
    ing_id = {i["name"]: i["id"] for i in ingredients}

    notes = [{"id": f"n{k}", "text": l["phrase"], "from_segments": [l["segment_id"]]}
             for k, l in enumerate([l for l in labels if l["action"] == "move_to_notes"], start=1)]

    questions = []
    asked_about = set()
    for l in labels:
        if l["action"] != "ask_question":
            continue
        if l["ingredient"] and l["hidden_amount"]:
            about, fills = ing_id[l["ingredient"]], "amount"
        elif l["step"] is not None:
            about, fills = f"s{l['step'] + 1}", "note"
        else:
            about, fills = (ing_id[l["ingredient"]] if l["ingredient"] else None), "note"
        asked_about.add(about)
        questions.append({"id": f"q{len(questions) + 1}", "text": l["expected_question"], "about": about,
                          "fills": fills, "reason": "underspecified" if l["type"] == "U" else "unsaid",
                          "answer": None, "state": "open"})
    # check.py: every null amount needs one open amount question (optional items too)
    for i in ingredients:
        if i["amount"] is None and i["id"] not in asked_about:
            questions.append({"id": f"q{len(questions) + 1}", "text": f"How much {i['name']}?", "about": i["id"],
                              "fills": "amount", "reason": "underspecified", "answer": None, "state": "open"})

    recipe = {"schema_version": 1, "recipe_id": case["id"], "title": truth["title"], "ingredients": ingredients,
              "steps": steps, "notes": notes, "questions": questions}
    return RecipeFile.model_validate(recipe).model_dump()
