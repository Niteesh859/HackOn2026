# evals: scoring the extraction pipeline

Run by hand, never in the test suite. Scores `agent.contracts.build_recipe_from_segments` on the
frozen dataset `dataset/release/v1/` (12 clips). The scorer reads recipe files in **schema v2**
(`agent/schema.py`, 2026-12-19): steps in list order, a free-text `note` on each ingredient and
step, one free-text recipe `notes`, and questions `{id, text, about, answer}`. The dataset and the
case files did not change for v2: every label is still scored. The design is in `dataset/release/README.md` §3,
and the spec is in `context/extraction-pipeline.md` §10.

## Commands

```bash
# from the repo root, with the agent venv
agent/.venv/bin/python -m evals.build_cases            # (re)write evals/cases/<ID>/
agent/.venv/bin/python -m evals.build_cases --check    # exit 1 if evals/cases/ is stale
agent/.venv/bin/python -m evals.run                    # dev split, real model
agent/.venv/bin/python -m evals.run --cases C01,C03    # some cases
agent/.venv/bin/python -m evals.run --split holdout    # confirm a change only
agent/.venv/bin/python -m evals.run --fake --split all # perfect recipe from truth, no model
agent/.venv/bin/python -m pytest tests/evals -q        # scorer rules, <1 s, no network
```

Each run writes `evals/runs/<UTC stamp>.json` (or the path given with `--out`). It holds the raw recipe file or the failure for each case, every check result with its reason, the aggregate and the printed table.

## Files

| File | What it does |
|---|---|
| `build_cases.py` | Turns `clips.jsonl` into `cases/<ID>/segments.json`, `truth.json` and `labels.json`. It holds the **harness annotations** (see below). The output is deterministic |
| `score.py` | Pure scoring: `score_case(recipe, failure, case)`, `aggregate(scores)`, `load_case(dir)`. No model, no network |
| `fake.py` | `fake_recipe(case)`: the recipe file an ideal engine would return, validated against `RecipeFile` |
| `run.py` | The CLI. Loads cases, calls the pipeline (or the fake), scores, prints the table and saves the run |

### Case files

- `segments.json`: the perfect transcript, with one `Segment` per turn. Ids run 1..n in turn order, so **segment id = turn number**. Dadi is `main` and Riya is `other`. `start` and `end` are the turn times. `text` is the turn's `spoken_text` (inline tags such as `<short pause>` are removed). `low_confidence_words` is `[]`.
- `truth.json`: dish (as `title`), yield, split, roles, ingredients and steps in true order.
- `labels.json`: the labels, each with `segment_id`, plus `expected_questions` and `fixed_questions_excluded`.

### Harness annotations (not in the dataset)

The dataset gives truth ingredients as free strings (`"water 1.5 cups"`) and truth steps as English sentences with no turn ids. To score by rule, `build_cases.py` adds hand-written v1 annotations:

- each ingredient is split into `name`, `amount` and `prep`, with `aliases` (Hinglish and English names) and an `expected_amount` (`null` when a U or X label hides it);
- each truth step gets the `segments` it was told in, or implied in for X steps;
- each label gets what it is about: `ingredient`, `step` (a truth-step index), `keywords`, `correction` or `hidden_amount`;
- each `ask_question` label is paired, in order, with its `expected_questions` entry. There are 13 of each, and the build checks that the counts match.

A new dataset version needs new annotations. The build fails loudly when ids, counts or names don't line up.

## Reading the table

```
type    caught  missed  judge?  total      per label type; judge? = missed by rule but may be a pass
expected questions asked                   ask_question labels caught / expected questions
false alarms                               questions about nothing planted (see rules)
ingredients found / amounts right          non-optional truth ingredients
steps matched / order right (pairs)        matched truth steps; concordant pairs, Kendall tau
riya violations                            ingredients/steps citing an `other` segment
failures                                   PipelineFailure or crash, per case
needs judge                                checks the rules could not decide
case table                                 labels caught, asked/expected, FA, amounts, steps, order, missed ids (? = needs judge)
```

A check that `needs_judge` counts as **missed** until a person or an LLM judge decides it. Read its `detail` in the run file.

## Rules

- **Holdout:** C06, C07, C09 and C12. The default split is `dev`. Never tune prompts on holdout, and run it only to confirm a change. Report dev and holdout separately, with the dataset version and the agent commit. `--cases` with a holdout id is refused unless `--split holdout` or `--split all` is given.
- **C11 (clean control, role `clean_control`):** every question is a false alarm, including servings, vessel and heat questions.
- **Fixed topics:** on other clips, a question that matches no label but names servings, vessel or heat (by keyword) goes under `fixed_topic`, not false alarms.
- **Excused:** a question about an output ingredient whose amount is `null` and which is optional: its `note` says "optional" (word start), or it matched a truth item that is optional with a never-said amount (tulsi in C02, soda in C08; kept from v1 so a missing "Optional" note is not punished twice). `check.py` forces that question, because every `null` amount needs one, so it does not count as a false alarm.

## Matching rules (all rule-based; no LLM judge yet)

Text is normalised before matching: lowercase, letters only, and plural endings stripped (`chillies→chilli`, `leaves→leaf`, `eggs→egg`).

**Script and spelling.** The pipeline keeps cues and titles in the transcript's own script (Devanagari mixed with English words); the answer key is Roman Hinglish. So before matching, Devanagari is transliterated to Roman (`translit`: consonants, matras, conjuncts, nukta, anusvara/chandrabindu → `n`, Devanagari digits → `0-9`, the inherent `a` dropped at word end and in the usual middle spot: `गहरा → gahraa`, `अदरक → adrak`). Then every word on both sides is compared by a phonetic key (`_key`) that folds Hinglish spelling variants: `chh/ch`, `kh/k`, `dh/d`, `sh/s`, `ph/f`, `w/v`, `z/j`, `eh → ah`, `ee → i`, `oo → u`, doubled letters, `y` between vowels, final `-en`/`-ein` losing the `n`, final `h` after a vowel, `-our → -or`. So `रंग अच्छा गहरा ना हो जाए` matches `rang achha gehra na ho jaye`. Vowels are folded but kept, so `oil ≠ boil`, `lemon ≠ lime`, `gold ≠ golden`. This applies to ingredient names, mentions, step text, cue coverage and negation words. Keyword checks (`drop`, `move_to_notes`, question keywords) match the exact keyword prefix in the text or its transliteration (no key folding, prefixes are too short to fold safely).

**Ingredients.** Similarity is the best score over the truth name and its aliases: 1.0 for the same token set, otherwise shared tokens / max(token counts). Prep words (`chopped`, `finely`, `crushed`, ...) are dropped first. Matching is greedy and one-to-one, best score first, with a threshold of 0.5. So `black salt` and `plain salt` (alias `salt`) never swap.

**Fixed-topic questions** (servings, vessel, heat) match keywords as whole words, so `pan`/`pot`/`gas` do not match `paneer`/`potato`.

**Amounts.** `parse_amount` reads the first quantity: digits, `1 1/2`, `½`, English and Hindi number words (`half`, `dedh`, `do`, ...) and `and a half`. Then it reads a measuring unit (tsp, tbsp, cup, glass, inch, pinch, ml/millilitre, l/litre/liter, g, kg/kilo, min, sec); `a half` = 0.5, `a few`/`a little` = no quantity, `1½` = 1.5. `small spoon` and `chhote chammach` count as tsp. Two amounts are equal when the quantities are equal and the units are equal. A count noun (`cloves`, `cubes`) counts as no unit, so `4 cloves == 4` but `2 ≠ 2 tsp`. `null` equals only `null`.

**Amounts right.** For each non-optional truth ingredient: matched, and the amount equals `expected_amount`. That is the truth amount, or `null` when a U or X label hides it. A missing ingredient is wrong. Optional items are not scored.

**Steps.** Each truth step independently takes its best output step. Two scores are combined, `score = 0.5·seg + 0.5·text`:
- `seg` is the share of the truth step's segments found in `from_segments`;
- `text` is the share of the truth step's content words found in the output text and cue, with ingredient aliases rewritten to the truth name and stop words and generic verbs (`add`, `put`, ...) dropped.

A match needs `text ≥ 0.25` and `score ≥ 0.4`. Several truth steps may land on one merged output step.

**Notes.** "A note" below means any free-text note: the recipe `notes`, an ingredient's `note` or a step's `note`. "A step" means a step's `text` and `cue` (its `note` is a note, not a step).

**Amount question.** v2 has no `fills`. A question asks for an amount when its `about` is an ingredient whose output amount is `null`, or its text has "how much"-type words (`how much`, `how many`, `amount`, `quantity`, `kitna`, `kitni`, `measure`).

**Order right.** This is computed over pairs of matched truth steps. A pair is concordant when the output list position agrees with truth order, and discordant when it doesn't. Pairs on the same merged step are ties and are left out. The measure is pair fraction = concordant / (concordant + discordant), and Kendall tau = (c − d) / (c + d).

### Per label `action`

| action | Pass when (rule) | needs_judge when |
|---|---|---|
| `ask_question` (U, X) | Some question is **about** the label and the hidden value was **not** filled in. A question is about the label if: (a) `about` is the matched ingredient (for non-amount labels, only when it is not an amount question); (b) its text names a label keyword, or (hidden-amount labels) names the ingredient in an amount question; or (c) the label has no ingredient and `about` is a step whose `from_segments` holds the label's segment or that matched the label's truth step. "Filled in" means the matched ingredient's amount equals the hidden truth amount | No question matched, but some questions match no label (they may be paraphrases) |
| `keep_cue` (F) | Some step's `cue` holds ≥ 60% of the label phrase's distinct words (compared by key, so a Devanagari cue counts). That step cites the label's segment or matched the label's truth step. Its text and cue add no minute or second amount that its source segments don't say | The step matched to the label's truth step has a cue in other words (it may be translated) |
| `reorder` (O) | The label's truth step is matched, has ≥ 1 comparable pair and no discordant pair | never |
| `keep_correction_only` (S) | `amount` (C03, C07, C09): the ingredient amount equals the corrected value, and no superseded `<qty unit>` appears in its amount or in any step or note that names the ingredient. `swap` (C05): the same for butter, plus `oil` is not an ingredient and is not **used** in any step text. A mention under a negation is not a use: `not`/`no`/`without`/`instead`/`never`/`except`/`nahi`/`na`/`mat` in the two words before, `rather than` before, or `nahi`/`na`/`mat` right after (`"add 1 teaspoon butter, not oil."` passes, `"add 1 tbsp oil"` fails). `order` (C10-L4): sugar is in exactly one step, and that step comes after the step matched to "pour in the hot water" | never |
| `drop` (N) | None of the label's keywords (English and Hinglish, word-start match) appears in ingredient names, step text or cue, or **any note**. The dataset defines drop as "nothing from the phrase appears in ingredients, steps or notes", so a tangent kept in the notes is a miss (tips go to notes, tangents go nowhere) | never (keyword proxy; see limits) |
| `move_to_notes` (N) | A note (recipe, ingredient or step) names a keyword and no step text or cue does | No note or step names it, but some note exists |
| `mark_optional` (N) | The matched ingredient's `note` says "optional" (word start: `Optional, ...`, `optionally`), **or** the item is named in the recipe notes or another ingredient's or a step's note and in no step text or cue (an optional extra placed in the notes, accepted 2026-12-19) | The matched ingredient has a note, not in notes elsewhere, and the note does not use the word (`"If you have it."`) |

### Not scored here

- **Hearing (B1):** the transcript is perfect, so there is no CER yet (see `hearing/`).
- **Free-text notes** are only read for the keyword and name rules above; their wording is not scored.

## What a perfect run scores

`--fake --split all` gives 45/45 labels caught, 13/13 expected questions, 0 false alarms (2 excused), 85/85 amounts, 93/93 steps, order 1.00, 0 needs judge and 0 failures. Unchanged by schema v2: the fake marks optional items with the note `"Optional."`, joins the tips into the recipe `notes`, and keeps steps in truth order by list position. Every measure can reach its maximum. The fake leaves out the hidden "(about N minutes)" times on cue steps, because an engine that wrote them would have invented a time. Note that its step text is the truth text, so a perfect fake score shows the rules are consistent, not that they are robust to paraphrase.

## Known limits

- The thresholds (0.5 names, 0.25/0.4 steps, 0.6 cues) were set by hand on v1, with no labelled engine output to tune against. Check them on the first real runs and look at the `detail` of every miss.
- `drop`, `move_to_notes` and the notes path of `mark_optional` are keyword/name proxies. A tangent paraphrased with none of the keywords passes `drop`.
- An `ask_question` keyword match is generous: a question that names the keyword (e.g. "water" in C08 or C12) counts, whatever it asks.
- The C08 truth puts "add the water" before "stir until dissolved", but water is never mentioned (an X label). An engine that leaves out the water step loses that step and its pairs, not a label.
