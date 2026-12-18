"""The ONLY place the Bedrock model and Strands agent are set up.

Strands Agents 1.70: `BedrockModel(model_id=..., region_name=..., temperature=...)` and
`Agent(model=..., system_prompt=..., tools=[], callback_handler=None)`; one call with
`agent(prompt, structured_output_model=DraftRecipe, limits={"structured_output_attempts": 1})`
returns an AgentResult whose `.structured_output` is the parsed pydantic model.
Strands is imported lazily so importing this module needs no credentials or network.
"""

from __future__ import annotations

from . import config
from .schema import DraftRecipe


def _build_agent(system_prompt: str):
    """Build a Strands Agent on Bedrock from config.

    Cases:
    - BEDROCK_MODEL_ID unset -> config.ConfigError, raised before Strands is imported
      or any model / agent is built
    - bad MODEL_TEMPERATURE -> config.ConfigError
    - AWS_REGION unset -> region_name=None (Strands picks its default region)
    - otherwise -> Agent with BedrockModel(model_id, region_name, temperature), no tools,
      no callback handler (no streaming to stdout)
    """
    settings = config.load()
    model_id = settings.require_model_id()

    from strands import Agent
    from strands.models import BedrockModel

    model = BedrockModel(
        model_id=model_id,
        region_name=settings.aws_region,
        temperature=settings.model_temperature,
    )
    return Agent(model=model, system_prompt=system_prompt, tools=[], callback_handler=None)


def call_extract_model(system_prompt: str, user_text: str) -> dict:
    """Make exactly one structured-output call and return the DraftRecipe as a dict.

    Cases:
    - model returns a valid DraftRecipe -> its model_dump()
    - Strands cannot parse the output (StructuredOutputException) -> raised to the caller
    - Strands stops at the structured-output attempt limit (no output) -> ValueError
    - BEDROCK_MODEL_ID unset -> config.ConfigError, no agent built
    No retries here: extract.py owns the single retry.
    """
    agent = _build_agent(system_prompt)
    # structured_output_attempts=1: Strands would otherwise retry a bad structured output without bound.
    result = agent(user_text, structured_output_model=DraftRecipe, limits={"structured_output_attempts": 1})
    draft = result.structured_output
    if draft is None:
        raise ValueError(f"model returned no structured output (stop_reason={result.stop_reason})")
    return draft.model_dump()
