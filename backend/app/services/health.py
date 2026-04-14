from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path

from app.api.schemas.health import HealthResponse, OllamaHealth, PathHealth
from app.core.config import Settings


def _dir_writable(path: os.PathLike[str]) -> bool:
    p = os.fspath(path)
    try:
        os.makedirs(p, exist_ok=True)
        test = os.path.join(p, ".write_probe")
        with open(test, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(test)
        return True
    except OSError:
        return False


def _ollama_model_names(settings: Settings) -> tuple[bool, bool, str | None]:
    """
    Return (reachable, model_available, detail).

    ``model_available`` is true if a tag exists for the configured model
    (e.g. ``llama3.2`` matches ``llama3.2:latest``).
    """
    url = f"{settings.ollama_host_normalized}/api/tags"
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=3) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return False, False, f"Ollama HTTP error: {e.code}"
    except urllib.error.URLError as e:
        return False, False, f"Cannot reach Ollama at {settings.ollama_host_normalized}: {e.reason}"
    except TimeoutError:
        return False, False, "Ollama health check timed out."
    except OSError as e:
        return False, False, str(e)

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return True, False, "Ollama returned invalid JSON from /api/tags."

    names: list[str] = []
    for item in payload.get("models") or []:
        if isinstance(item, dict) and isinstance(item.get("name"), str):
            names.append(item["name"])

    wanted = settings.ollama_model.lower().strip()
    available = any(
        n.lower() == wanted or n.lower().startswith(f"{wanted}:")
        for n in names
    )
    return True, available, None if available else f"Model '{settings.ollama_model}' not found in `ollama list`. Run: ollama pull {settings.ollama_model}"


def build_health_response(settings: Settings) -> HealthResponse:
    base: Path = settings.base_resume_path_resolved
    out: Path = settings.output_dir_resolved

    base_exists = base.is_file()
    base_usable = base_exists and os.access(base, os.R_OK)
    base_detail: str | None = None
    if not base_exists:
        base_detail = "File does not exist"
    elif not base_usable:
        base_detail = "File is not readable"

    out_detail: str | None = None
    if out.exists() and not out.is_dir():
        out_usable = False
        out_detail = "Path exists but is not a directory"
    else:
        out_usable = _dir_writable(out)
        if not out_usable:
            out_detail = "Directory could not be created or is not writable"

    reachable, model_ok, ollama_detail = _ollama_model_names(settings)

    ollama = OllamaHealth(
        host=settings.ollama_host_normalized,
        model=settings.ollama_model,
        reachable=reachable,
        model_available=model_ok,
        detail=ollama_detail,
    )

    overall = base_usable and out_usable and reachable and model_ok

    return HealthResponse(
        ok=overall,
        ollama=ollama,
        base_resume=PathHealth(
            path=str(base),
            exists=base_exists,
            usable=base_usable,
            detail=base_detail,
        ),
        output_dir=PathHealth(
            path=str(out),
            exists=out.is_dir(),
            usable=out_usable,
            detail=out_detail,
        ),
    )
