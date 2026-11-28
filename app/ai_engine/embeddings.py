"""Text similarity for matching: OpenAI embeddings when configured, otherwise a local TF-IDF fallback.

Both produce a 0..1 "description similarity". The method used is always reported with the score.
"""

import math
import re
from collections import Counter
from typing import Protocol

import openai

from app.ai_engine.provider import LLMError
from app.core.config import get_settings

MAX_EMBED_CHARS = 8000
_STOP = set("""a an and are as at be by for from has have in is it its of on or our that the their this to
we will with you your they them who what when where which while about into over under more most other such
than then these those can could should would may might must not no nor only own same so too very just also
any all each both few some via per etc role team work working company join us job""".split())


class EmbeddingProvider(Protocol):
    model: str

    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class OpenAIEmbeddingProvider:
    def __init__(self, *, api_key: str, model: str, timeout: float) -> None:
        self._client = openai.AsyncOpenAI(api_key=api_key, timeout=timeout, max_retries=2)
        self.model = model

    async def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), 100):
            batch = [t[:MAX_EMBED_CHARS] or " " for t in texts[i:i + 100]]
            try:
                response = await self._client.embeddings.create(model=self.model, input=batch)
            except openai.OpenAIError as exc:
                raise LLMError(f"OpenAI embeddings failed: {type(exc).__name__}") from exc
            out.extend(item.embedding for item in sorted(response.data, key=lambda d: d.index))
        return out


def get_embedding_provider() -> EmbeddingProvider | None:
    settings = get_settings()
    if not settings.OPENAI_API_KEY:
        return None
    return OpenAIEmbeddingProvider(api_key=settings.OPENAI_API_KEY, model=settings.OPENAI_EMBEDDING_MODEL,
                                   timeout=settings.OPENAI_TIMEOUT_SECONDS)


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def embedding_similarity(a: list[float], b: list[float]) -> float:
    """Map embedding cosine (unrelated ~0.15, strongly related ~0.6 for text-embedding-3) to 0..1."""
    return max(0.0, min(1.0, (cosine(a, b) - 0.15) / 0.45))


def tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z][a-z0-9+#.]{1,30}", text.lower()) if t not in _STOP]


class LexicalSimilarity:
    """TF-IDF cosine over a batch of documents (used when no embedding provider is configured)."""

    def __init__(self, documents: list[str]) -> None:
        self.n = max(1, len(documents))
        self.df: Counter[str] = Counter()
        for doc in documents:
            self.df.update(set(tokens(doc)))

    def _vector(self, text: str) -> dict[str, float]:
        tf = Counter(tokens(text))
        return {t: (1 + math.log(c)) * math.log((1 + self.n) / (1 + self.df.get(t, 0)) + 1) for t, c in tf.items()}

    def similarity(self, a: str, b: str) -> float:
        va, vb = self._vector(a), self._vector(b)
        dot = sum(w * vb.get(t, 0.0) for t, w in va.items())
        na, nb = math.sqrt(sum(w * w for w in va.values())), math.sqrt(sum(w * w for w in vb.values()))
        raw = dot / (na * nb) if na and nb else 0.0
        return max(0.0, min(1.0, raw / 0.35))  # TF-IDF cosine of a good match is ~0.3+
