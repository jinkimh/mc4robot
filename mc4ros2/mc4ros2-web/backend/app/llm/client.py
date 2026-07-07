"""OpenAI API wrapper (async-safe)."""

import asyncio
import logging

log = logging.getLogger(__name__)


class LlmEngine:
    """Thin async wrapper around the OpenAI client."""

    def __init__(self, api_key: str, model: str) -> None:
        self._api_key = api_key
        self._model = model
        self._client = None  # lazy init

    def _get_client(self):
        if self._client is None:
            try:
                from openai import OpenAI
                self._client = OpenAI(api_key=self._api_key)
            except ImportError:
                raise RuntimeError("openai package not installed — run: pip install openai")
        return self._client

    async def complete(
        self,
        system: str,
        user: str,
        max_tokens: int = 2048,
    ) -> str:
        """Run a single-turn completion. Non-blocking via run_in_executor."""
        loop = asyncio.get_event_loop()

        def _sync_call() -> str:
            client = self._get_client()
            response = client.chat.completions.create(
                model=self._model,
                max_tokens=max_tokens,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            )
            return response.choices[0].message.content

        return await loop.run_in_executor(None, _sync_call)

    @property
    def enabled(self) -> bool:
        return bool(self._api_key)


def _build_engine() -> LlmEngine:
    from app.config import settings
    return LlmEngine(api_key=settings.openai_api_key, model=settings.llm_model)


# Module-level singleton
llm_engine = _build_engine()
