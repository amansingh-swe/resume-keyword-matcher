"""Local Ollama HTTP client for chat completions with JSON structured parsing."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Protocol, TypeVar, runtime_checkable

from pydantic import BaseModel

from app.core.config import Settings
from app.llm.json_parse import parse_model_json_lenient

T = TypeVar("T", bound=BaseModel)

_CHAT_TIMEOUT_S = 120


@runtime_checkable
class LLMClient(Protocol):
    def complete_json(
        self,
        *,
        system: str,
        user: str,
        response_model: type[T],
        raw_output_path: Path | None = None,
    ) -> T: ...


class OllamaLLMClient:
    """POSTs to Ollama ``/v1/chat/completions`` for the configured model (e.g. ``llama3.2``)."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._url = f"{settings.ollama_openai_base_url}/chat/completions"
        self._model = settings.ollama_model

    def complete_json(
        self,
        *,
        system: str,
        user: str,
        response_model: type[T],
        raw_output_path: Path | None = None,
    ) -> T:
        payload = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.2,
        }
        body = json.dumps(payload).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": f"Bearer {self._settings.ollama_api_key}",
        }
        req = urllib.request.Request(self._url, data=body, method="POST", headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=_CHAT_TIMEOUT_S) as resp:
                raw_bytes = resp.read()
        except urllib.error.HTTPError as e:
            snippet = e.read().decode("utf-8", errors="replace")[:500]
            raise RuntimeError(f"Ollama HTTP {e.code}: {snippet}") from e
        except urllib.error.URLError as e:
            raise RuntimeError(f"Ollama request failed: {e.reason}") from e
        except TimeoutError as e:
            raise RuntimeError("Ollama chat request timed out.") from e
        except OSError as e:
            raise RuntimeError(f"Ollama request error: {e}") from e

        try:
            data = json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError as e:
            snippet = raw_bytes[:500].decode("utf-8", errors="replace")
            raise RuntimeError(f"Ollama returned invalid JSON: {snippet}") from e

        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise RuntimeError(f"Ollama response missing choices: {str(data)[:500]}")
        first = choices[0]
        if not isinstance(first, dict):
            raise RuntimeError("Ollama response: choices[0] is not an object.")
        message = first.get("message")
        if not isinstance(message, dict):
            raise RuntimeError("Ollama response: missing message object.")
        content = message.get("content")
        raw = (content if isinstance(content, str) else "" if content is None else str(content)).strip()
        if not raw:
            raise RuntimeError("Ollama returned an empty message.")
        # if raw_output_path is not None:
            # raw_output_path.parent.mkdir(parents=True, exist_ok=True)
            # raw_output_path.write_text(raw, encoding="utf-8")
        return parse_model_json_lenient(raw, response_model)


def get_llm_client(settings: Settings) -> LLMClient:
    return OllamaLLMClient(settings)
