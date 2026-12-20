"""The ONLY place the extraction model and Strands agent are set up.

Two providers, picked by MODEL_PROVIDER (config.py):
- openrouter (default): Strands `OpenAIModel(client_args={"base_url", "api_key"}, model_id=..., params={"temperature"})`
  against OpenRouter's OpenAI-compatible API (strands/models/openai.py:142, needs the `openai` package).
- bedrock: `BedrockModel(model_id=..., region_name=..., temperature=...)`.
Both: `Agent(model=..., system_prompt=..., tools=[], callback_handler=None)`; one call with
`agent(prompt, structured_output_model=DraftRecipe, limits={"structured_output_attempts": 1})`
returns an AgentResult whose `.structured_output` is the parsed pydantic model. Strands does
structured output as a tool call, so an OpenRouter model must support `tools` (and `tool_choice`).
Strands is imported lazily so importing this module needs no credentials, packages or network.
"""

from __future__ import annotations

from . import config
from .schema import DraftRecipe


def _build_model(settings: config.Settings):
    """Build the Strands model for the configured provider.

    Cases:
    - provider openrouter -> OPENROUTER_MODEL and OPENROUTER_API_KEY checked first (ConfigError,
      raised before Strands / openai are imported), then OpenAIModel with base_url, api_key,
      model_id and params={"temperature": MODEL_TEMPERATURE}
    - provider bedrock -> BEDROCK_MODEL_ID checked first (ConfigError before import), then
      BedrockModel(model_id, region_name=AWS_REGION or None, temperature)
    """
    model_id = settings.require_model_id()
    if settings.model_provider == "openrouter":
        api_key = settings.require_openrouter_key()
        from strands.models.openai import OpenAIModel

        return OpenAIModel(
            client_args={"base_url": settings.openrouter_base_url, "api_key": api_key},
            model_id=model_id,
            params={"temperature": settings.model_temperature},
        )

    from strands.models import BedrockModel

    return BedrockModel(
        model_id=model_id,
        region_name=settings.aws_region,
        temperature=settings.model_temperature,
    )


def _build_agent(system_prompt: str):
    """Build a Strands Agent on the configured provider.

    Cases:
    - bad MODEL_PROVIDER or MODEL_TEMPERATURE -> config.ConfigError
    - model id (or OpenRouter key) unset -> config.ConfigError, raised before Strands is imported
      or any model / agent is built
    - otherwise -> Agent with the provider's model, no tools, no callback handler (no streaming to stdout)
    """
    settings = config.load()
    model = _build_model(settings)

    from strands import Agent

    return Agent(model=model, system_prompt=system_prompt, tools=[], callback_handler=None)


def call_extract_model(system_prompt: str, user_text: str) -> dict:
    """Make exactly one structured-output call and return the DraftRecipe as a dict.

    Cases:
    - model returns a valid DraftRecipe -> its model_dump()
    - Strands cannot parse the output (StructuredOutputException) -> raised to the caller
    - Strands stops at the structured-output attempt limit (no output) -> ValueError
    - model id / OpenRouter key unset, bad provider -> config.ConfigError, no agent built
    No retries here: extract.py owns the single retry.
    """
    agent = _build_agent(system_prompt)
    # structured_output_attempts=1: Strands would otherwise retry a bad structured output without bound.
    result = agent(user_text, structured_output_model=DraftRecipe, limits={"structured_output_attempts": 1})
    draft = result.structured_output
    if draft is None:
        raise ValueError(f"model returned no structured output (stop_reason={result.stop_reason})")
    return draft.model_dump()
