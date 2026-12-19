# Decisions

Settled choices. Newest first. Each says who decided, when and why.

## 2026-12-19 · One branch for the agent v0 work
- Decided by: the user. The five stacked branches (evals-dataset, agent-extraction-pipeline, agent-transcribe, agent-free-providers, agent-recipe-format-v2) became one branch, `feature/agent-pipeline-v0` (49 commits, nothing lost), with one PR to `dev`. A one-off exception to "one feature per branch"; new work goes back to one branch per feature.

## 2026-12-19 · Recipe content rules
- Decided by: the user
- Tangents (family stories, memories, gossip) are **dropped**, never kept in `notes`. Notes hold only cooking-relevant tips, warnings, variations and serving ideas.
- The dish **title and cues stay in the original language and script** of the transcript (Fish writes Hindi in Devanagari), never translated or transliterated. Step text, notes and questions stay in simple English.
- Every ingredient with no amount gets **exactly one** question about it; its answer becomes the amount.

## 2026-12-19 · Recipe file schema v2
- Decided by: the user. Trimmed fields (optional, certain, order, fills, reason, state, note objects); free-text `note` on ingredients and steps, free-text recipe `notes`. Details: `context/extraction-pipeline.md` §7.

## 2026-12-19 · Speech to text: Fish Audio ASR; extraction model: OpenRouter free model
- Decided by: the user
- Why: the project AWS account is on the Free plan. Amazon Transcribe is denied by its `FreeTierSCP`, and every Bedrock model is `NOT_AUTHORIZED` with zero quota.
- What: `HEAR_PROVIDER=fish_audio` (default) and `MODEL_PROVIDER=openrouter` (default). Transcribe and Bedrock stay available as second providers. Spec §2 updated.
- Cost: OpenRouter free models cost nothing (limited to 50 requests a day). Fish ASR is paid per audio hour (about $0.01 for the 12 eval clips).

## Earlier
- Audio only, no video; no custom vocabulary (spec §2).
