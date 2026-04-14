"""Extract editable resume paragraphs, apply revisions, save a new .docx (never mutates the template)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Iterator

from docx import Document
from docx.text.paragraph import Paragraph
from pydantic import BaseModel, Field

from app.core.config import Settings


class DocxPipelineError(ValueError):
    """Invalid paths, revision ids, or document state."""


class EditableBlock(BaseModel):
    """One LLM-editable paragraph in stable document order."""

    id: int = Field(ge=0, description="Index into the editable-paragraph list.")
    text: str


class BlockRevision(BaseModel):
    id: int = Field(ge=0)
    text: str


def _style_name(paragraph: Paragraph) -> str:
    try:
        return (paragraph.style.name or "").strip()
    except (AttributeError, ValueError):
        return ""


def _style_lower(paragraph: Paragraph) -> str:
    return _style_name(paragraph).lower()


def _is_heading_level(style_lower: str, level: int) -> bool:
    target = f"heading {level}"
    if style_lower == target:
        return True
    # Linked / variant styles, e.g. "Heading 2 Char"
    return style_lower.startswith(target + " ")


def _matches_any_substring(haystack: str, needles: tuple[str, ...]) -> bool:
    return any(n in haystack for n in needles)


def iter_editable_paragraphs(document: Document, settings: Settings) -> Iterator[Paragraph]:
    """
    Yield non-empty paragraphs that are either list-style bullets or body text
    under a Heading 2 whose text matches ``editable_section_heading_pattern``.
    """
    section_open = False
    heading_re = settings.editable_section_heading_regex
    list_tokens = settings.editable_list_style_tokens
    body_tokens = settings.editable_body_style_tokens

    for paragraph in document.paragraphs:
        style_lower = _style_lower(paragraph)
        raw = paragraph.text or ""

        if _is_heading_level(style_lower, 1):
            section_open = False
            continue

        if _is_heading_level(style_lower, 2):
            section_open = bool(heading_re.search(raw))
            continue

        text = raw.strip()
        if not text:
            continue

        if _matches_any_substring(style_lower, list_tokens):
            yield paragraph
            continue

        if section_open and _matches_any_substring(style_lower, body_tokens):
            yield paragraph


def _editable_paragraph_list(document: Document, settings: Settings) -> list[Paragraph]:
    return list(iter_editable_paragraphs(document, settings))


def extract_editable_blocks_from_path(docx_path: Path, settings: Settings) -> list[EditableBlock]:
    """Load ``docx_path`` and return editable blocks with stable integer ids."""
    path = docx_path.resolve()
    if not path.is_file():
        raise DocxPipelineError(f"DOCX not found: {path}")
    document = Document(str(path))
    paragraphs = _editable_paragraph_list(document, settings)
    return [EditableBlock(id=i, text=(p.text or "")) for i, p in enumerate(paragraphs)]


def _set_paragraph_text(paragraph: Paragraph, text: str) -> None:
    """Replace visible text; keep the first run when possible to preserve local character formatting."""
    runs = paragraph.runs
    if not runs:
        paragraph.add_run(text)
        return
    runs[0].text = text
    for run in runs[1:]:
        run.text = ""


def apply_revisions_and_save(
    base_docx_path: Path,
    output_dir: Path,
    revisions: Iterable[BlockRevision],
    *,
    settings: Settings,
    basename: str | None = None,
) -> Path:
    """
    Load the base resume, apply revisions by block id, write a new file under ``output_dir``.

    Never writes to ``base_docx_path``. Creates ``output_dir`` if needed.
    """
    base = base_docx_path.resolve()
    out = output_dir.resolve()

    if not base.is_file():
        raise DocxPipelineError(f"Base DOCX not found: {base}")

    out.mkdir(parents=True, exist_ok=True)
    if out.is_file():
        raise DocxPipelineError(f"OUTPUT_DIR is not a directory: {out}")

    document = Document(str(base))
    paragraphs = _editable_paragraph_list(document, settings)
    n = len(paragraphs)

    rev_list = list(revisions)
    by_id = {r.id: r.text for r in rev_list}
    if len(by_id) != len(rev_list):
        raise DocxPipelineError("Duplicate revision ids in payload.")

    for block_id in by_id:
        if block_id < 0 or block_id >= n:
            raise DocxPipelineError(
                f"Revision id {block_id} is out of range for this document (0..{n - 1})."
            )

    resolved_base = base.resolve()
    for block_id, new_text in by_id.items():
        target = paragraphs[block_id]
        _set_paragraph_text(target, new_text)

    if basename:
        name_part = Path(basename.strip()).name.replace("/", "_").replace("\\", "_")
        if not name_part or name_part in (".", ".."):
            raise DocxPipelineError("Invalid basename for output file.")
        if not name_part.lower().endswith(".docx"):
            name_part = f"{name_part}.docx"
        dest = (out / name_part).resolve()
    else:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        short = uuid.uuid4().hex[:8]
        dest = out / f"resume_{stamp}_{short}.docx"

    if dest.resolve() == resolved_base:
        raise DocxPipelineError("Refusing to overwrite the base resume; pick a different OUTPUT_DIR or basename.")

    document.save(str(dest))
    return dest
