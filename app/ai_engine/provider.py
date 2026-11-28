"""LLM provider abstraction. The app works without any provider (rule-based fallback)."""

from typing import Any, Protocol

from app.core.config import get_settings


class LLMError(Exception):
    """Any provider failure (network, quota, invalid output). Callers fall back gracefully."""


class LLMProvider(Protocol):
    name: str

    async def complete_json(self, *, system: str, user: str) -> dict[str, Any]:
        """Return the model's reply parsed as a JSON object."""
        ...


def get_llm_provider() -> LLMProvider | None:
    settings = get_settings()
    if not settings.OPENAI_API_KEY:
        return None
    from app.ai_engine.openai_provider import OpenAIProvider

    return OpenAIProvider(
        api_key=settings.OPENAI_API_KEY,
        model=settings.OPENAI_MODEL,
        timeout=settings.OPENAI_TIMEOUT_SECONDS,
    )
