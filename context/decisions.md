# Decisions

Settled choices. Newest first. Each says who decided, when and why.

## 2026-12-19 · Speech to text: Fish Audio ASR; extraction model: OpenRouter free model
- Decided by: the user
- Why: the project AWS account is on the Free plan. Amazon Transcribe is denied by its `FreeTierSCP`, and every Bedrock model is `NOT_AUTHORIZED` with zero quota.
- What: `HEAR_PROVIDER=fish_audio` (default) and `MODEL_PROVIDER=openrouter` (default). Transcribe and Bedrock stay available as second providers. Spec §2 updated.
- Cost: OpenRouter free models cost nothing (limited to 50 requests a day). Fish ASR is paid per audio hour (about $0.01 for the 12 eval clips).

## Earlier
- Audio only, no video; no custom vocabulary (spec §2).
