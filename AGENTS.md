# Andaaz Se — start here

Several people and agents work on this repo at once. Each one works in 1 or 2 folders.

Before you do anything, read these in order:
1. `context/NOTES.md`: the workflow, tech stack, who works where, and a summary of every folder.
2. `<your folder>/NOTES.md`: instructions, tech stack, handoff and dev context for the folder you work in.

Follow the **Workflow** in `context/NOTES.md` (diagram: `context/git-workflow.svg`):
- Never push to `main` or commit straight to `dev`.
- Branch from `dev` as `feature/<folder>-<task>`, make small commits, and open a PR to `dev` only when the feature is done.
- Design every API and logic function for all its cases, and test as `context/testing.md` says.
- Every error that can be tested gets a test that reproduces it, added with the fix.
- Before the PR, run `tests/<your folder>/` (skip if none) and update the notes.
