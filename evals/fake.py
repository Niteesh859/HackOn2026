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
    truth, labels = case["truth"], case["labels"]["labels"]
    seg_start = {s["id"]: s["start"] for s in case["segments"]}
    first_main = next(s["id"] for s in case["segments"] if s["speaker"] == "main")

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
