# Testing

A three-day project needs about **25–35 small tests in total**. That's enough to stop the breakages that hurt without slowing anyone down. Each folder's `NOTES.md` repeats only its own part of this plan.

## Rules

1. Tests never touch the network, real AWS or a real LLM. Use fakes.
2. LLM output quality is never part of the test suite. It belongs in `evals/`, run by hand (dataset and eval design: `evals/dataset/release/README.md`).
3. The whole suite finishes in under 30 seconds.
4. While working, run only the tests for the folder you touched. Before a merge, run everything.
5. One test file per module. Plain names, no clever helpers.
6. Don't test code that only passes data through: handlers, config, response shaping.
7. **Every error becomes a test.** If an error can be tested, add a test that reproduces it, together with the fix. That's the regression suite.
8. Never delete or weaken a failing test to make it pass. Report it instead.

## Design for every case

Before you write an API or a logic function:

1. **List every case it can meet.** Use these techniques:
   - **Decision table** for permissions: owner or not × private or public = 4 cases.
   - **State transition** for recipe status: which status may follow which. Every other move is refused.
   - **Boundary values** for lists: zero, one and many (questions, recipes, steps).
   - **Bad paths:** missing or invalid input, not found, not allowed, already done (for example, a question answered twice).
2. **Write the list in the function's docstring** under `Cases:`.
3. **Make the code handle every case on the list.**
4. **Write tests only for the cases this plan asks for** (the tables below). The other cases must still be handled in code.

## Test types we use

| Type | Use it? | How |
|---|---|---|
| Unit | Yes, selectively | Only the logic that breaks things if wrong (below) |
| Integration | Yes, four | Four flows, with AWS and the LLM faked |
| Smoke | Yes, one | After each deploy: sign in, list recipes, get one |
| Regression | Yes, cheaply | Re-run the same suite; every testable error gets a test |
| System, acceptance | Manual | `tests/demo-checklist.md`, clicked through once a day |
| Usability, compatibility | Manual | Try it on one phone |
| Sanity | Skip | The smoke test covers it |
| Performance, load, stress | Skip | No real traffic in a hackathon |
| Security | No separate suite | The permission unit tests cover the main risk |

## Backend and agent: mid level

**Unit tests (the valuable 40%)**

| Branch | Folder | What to test | Why |
|---|---|---|---|
| A1 permissions | backend | The four owner and visibility cases | A mistake leaks someone's recipe |
| A4 jobs | backend | Allowed and refused status changes | A wrong status leaves a card stuck forever |
| A5 answers | backend | An answer lands in the right recipe line; skip works; a question can't be answered twice | The demo depends on it |
| B5 packaging | agent | A recipe file is accepted or rejected against the schema | The contract between both halves |
| B3 composing | agent | Fixed labelled segments give steps in the right order, with corrections dropped | Pure logic, no LLM needed |

**Integration tests (four, in `tests/backend/`)**

1. **Recipe lifecycle:** create, list, get, edit and delete against a fake database. A second user sees none of it.
2. **Public listing:** a recipe appears under public only after it's made public.
3. **Job hand-off:** an "audio arrived" event starts the job and moves the status. The agent is replaced by a fake that returns a fixed recipe file.
4. **Questions flow:** the recipe file is stored, questions are listed and answered, the recipe line is updated, and the recipe is finalised.

## Frontend: loose

- The type check and build must pass. This catches most breakages for free.
- `client.ts` tests: 3 or 4, with the network faked. Check that each call sends the right request and handles an error reply.
- One render test for the recipe page: given the sample recipe file, the steps, highlights and questions appear.
- Nothing else. No browser-driving tests and no visual snapshots: they're slow and break on every style change.

## The shared fixture

- **`tests/fixtures/recipe_file.json`** is the single sample recipe file.
- The backend tests, the frontend render test and the agent's packaging test all use it.
- If the recipe shape changes, all three fail at once, which is exactly when you want to know.
- Change it only together with `context/recipe-schema.md`, and log the change under **Contract changes** in `context/NOTES.md`.

## CI

- `.github/workflows/ci.yml` runs the suite on every PR and push to `dev` and `main`. For now it's a placeholder that checks nothing.
- When a folder gets its first tests, add its CI job in the same PR (backend: `pytest tests/backend`, agent: `pytest tests/agent`, frontend: type check, build, `tests/frontend/`).
- The smoke check and the demo checklist stay out of CI.

## Where tests live

| Path | Holds |
|---|---|
| `tests/backend/` | A1, A4, A5 unit tests and the four integration tests |
| `tests/agent/` | B3 and B5 unit tests |
| `tests/frontend/` | `client.ts` tests and the recipe page render test |
| `tests/fixtures/` | `recipe_file.json` and other shared samples |
| `tests/integration/` | Backend worker + agent in one Lambda on the local moto stack (`infra/local/`); hearing and model replayed. `RUN_INTEGRATION=1`, needs Docker |
| `tests/infra/` | What goes into the worker ZIP |
| `tests/smoke/` | The after-deploy smoke check. It isn't part of the suite, because it hits the real stack |
| `tests/demo-checklist.md` | The manual demo checklist |
