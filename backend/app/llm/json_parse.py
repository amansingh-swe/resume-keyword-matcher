"""Parse JSON from model text (handles optional ``` fences)."""

from __future__ import annotations

import json
from typing import TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


def strip_json_fences(raw: str) -> str:
    text = raw.strip()
    if not text.startswith("```"):
        return text
    lines = text.splitlines()
    if not lines:
        return text
    first = lines[0].strip()
    if first.startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines).strip()


def parse_model_json(text: str, model: type[T]) -> T:
    """Validate ``text`` as JSON into ``model``."""
    cleaned = strip_json_fences(text)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as e:
        raise ValueError(f"Model output is not valid JSON: {e}") from e
    try:
        return model.model_validate(data)
    except ValidationError as e:
        raise ValueError(f"Model JSON does not match schema: {e}") from e


def extract_first_json_object(text: str) -> str | None:
    """
    If the model wrapped JSON in prose, try to find the first `{...}` span.
    Best-effort; callers may still fail validation.
    """
    cleaned = strip_json_fences(text)
    start = cleaned.find("{")
    if start < 0:
        return None
    depth = 0
    in_str = False
    esc = False
    quote = ""
    for i in range(start, len(cleaned)):
        ch = cleaned[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == quote:
                in_str = False
            continue
        if ch in "\"'":
            in_str = True
            quote = ch
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return cleaned[start : i + 1]
    return None


def parse_model_json_lenient(text: str, model: type[T]) -> T:
    """Like ``parse_model_json`` but tries a fenced strip and first-object extraction."""
    try:
        return parse_model_json(text, model)
    except ValueError:
        blob = extract_first_json_object(text)
        if blob is None:
            raise
        return parse_model_json(blob, model)
