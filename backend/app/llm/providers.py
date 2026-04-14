"""Local Ollama client (OpenAI-compatible API) with JSON structured parsing."""

from __future__ import annotations

from typing import Protocol, TypeVar, runtime_checkable

from pydantic import BaseModel

from app.core.config import Settings
from app.llm.json_parse import parse_model_json_lenient

T = TypeVar("T", bound=BaseModel)


@runtime_checkable
class LLMClient(Protocol):
    def complete_json(self, *, system: str, user: str, response_model: type[T]) -> T: ...


class OllamaLLMClient:
    """Uses Ollama's `/v1` OpenAI-compatible chat completions (e.g. ``llama3.2``)."""

    def __init__(self, settings: Settings) -> None:
        from openai import OpenAI

        self._client = OpenAI(
            base_url=settings.ollama_openai_base_url,
            api_key=settings.ollama_api_key,
        )
        self._model = settings.ollama_model

    def complete_json(self, *, system: str, user: str, response_model: type[T]) -> T:
        completion = self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=0.2,
        )
        choice = completion.choices[0].message
        raw = (choice.content or "").strip()
        if not raw:
            raise RuntimeError("Ollama returned an empty message.")
        return parse_model_json_lenient(raw, response_model)


def get_llm_client(settings: Settings) -> LLMClient:
    return OllamaLLMClient(settings)
