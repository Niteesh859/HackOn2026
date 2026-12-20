# Andaaz Se — short summary

**Team Arise · Winter Hacks 2026 (Bharat Builds Tour, WeMakeDevs)**

Family recipes live in Hinglish voice notes full of *thoda sa* and *andaaz se*, late-mentioned ingredients, self-corrections and kitchen chatter. Plain transcription plus an LLM summary invents the missing amounts or flattens the sensory cues.

Andaaz Se turns a cooking recording into ordered steps. It keeps cues such as colour, smell and texture in the cook's own words. Every missing or vague amount becomes a question for the family, never a guess. Answers are applied by plain code, with no second AI call. Skipped ones stay flagged **Needs check**.

**Built on AWS:**

- Amplify (React) and Cognito.
- API Gateway and a Flask Lambda.
- DynamoDB with version-checked writes, and S3 with direct presigned uploads.
- An S3-triggered worker, with provider keys in SSM Parameter Store.

The worker runs a four-stage agent: Fish Audio ASR → pure-Python segmenting → one Strands Agents structured call through OpenRouter → rule checks.

**Results on our 12-clip synthetic Hinglish dataset (45 planted traps):**

- 168/168 key terms heard.
- 43/45 traps handled from a reference transcript, and 42/45 end to end.
- 84/85 amounts exact.
- 0 instructions taken from the second speaker.
- About $0.05 spent.

The project has 819 agent and eval unit tests, 85 frontend tests, and Docker/Moto Lambda integration tests in CI.

- **Live:** https://dev.d32b0r4c6g99zd.amplifyapp.com/
- **Code:** https://github.com/Niteesh859/HackOn2026/tree/dev
