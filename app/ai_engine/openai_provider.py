import json
from typing import Any

import openai

from app.ai_engine.provider import LLMError


class OpenAIProvider:
    name = "openai"

    def __init__(self, *, api_key: str, model: str, timeout: float) -> None:
        self._client = openai.AsyncOpenAI(api_key=api_key, timeout=timeout, max_retries=2)
        self._model = model

    async def complete_json(self, *, system: str, user: str) -> dict[str, Any]:
        try:
            response = await self._client.chat.completions.create(
                model=self._model,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                response_format={"type": "json_object"},
            )
        except openai.OpenAIError as exc:
            raise LLMError(f"OpenAI request failed: {type(exc).__name__}") from exc

        content = (response.choices[0].message.content or "") if response.choices else ""
        try:
            data = json.loads(content)
        except json.JSONDecodeError as exc:
            raise LLMError("OpenAI returned invalid JSON") from exc
        if not isinstance(data, dict):
            raise LLMError("OpenAI returned JSON that is not an object")
        return data
