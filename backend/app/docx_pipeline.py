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


class JobGroup(BaseModel):
    """Editable blocks belonging to one job entry within an experience section."""

    job_index: int
    heading: str = Field(description="Job title / company text from the heading paragraph.")
    blocks: list[EditableBlock]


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
    Yield non-empty paragraphs in document order that are editable.

    Yields summary body paragraphs first (under the matching Heading 1), then
    job-entry bullets/body paragraphs.  The order guarantees that block ids
    assigned by ``extract_summary_blocks_from_path`` (starting at 0) and
    ``extract_job_groups_from_path`` (starting at ``len(summary_blocks)``) map
    correctly to paragraph indices here.

    When ``job_entry_heading_level == 2`` every Heading 2 opens a job section.
    Otherwise Heading 2 is matched against ``editable_section_heading_pattern``
    and deeper headings act as job-entry markers.
    """
    section_open = False
    in_summary = False
    summary_re = settings.summary_heading_regex
    heading_re = settings.editable_section_heading_regex
    list_tokens = settings.editable_list_style_tokens
    body_tokens = settings.editable_body_style_tokens
    job_level = settings.job_entry_heading_level

    for paragraph in document.paragraphs:
        style_lower = _style_lower(paragraph)
        raw = paragraph.text or ""

        if _is_heading_level(style_lower, 1):
            in_summary = bool(summary_re.search(raw))
            section_open = False
            continue

        if _is_heading_level(style_lower, 2):
            in_summary = False
            if job_level == 2:
                section_open = True
            else:
                section_open = bool(heading_re.search(raw))
            continue

        text = raw.strip()
        if not text:
            continue

        # Summary body paragraphs come first in document order.
        if in_summary and _matches_any_substring(style_lower, body_tokens):
            yield paragraph
            continue

        # Job-entry bullet paragraphs.
        if _matches_any_substring(style_lower, list_tokens):
            if section_open:
                yield paragraph
            continue

        if section_open and _matches_any_substring(style_lower, body_tokens):
            yield paragraph


def _editable_paragraph_list(document: Document, settings: Settings) -> list[Paragraph]:
    return list(iter_editable_paragraphs(document, settings))


def extract_summary_blocks_from_path(docx_path: Path, settings: Settings) -> list[EditableBlock]:
    """Return body paragraphs under the summary Heading 1 with ids starting at 0."""
    path = docx_path.resolve()
    if not path.is_file():
        raise DocxPipelineError(f"DOCX not found: {path}")
    document = Document(str(path))

    summary_re = settings.summary_heading_regex
    body_tokens = settings.editable_body_style_tokens

    blocks: list[EditableBlock] = []
    in_summary = False

    for paragraph in document.paragraphs:
        style_lower = _style_lower(paragraph)
        raw = paragraph.text or ""

        if _is_heading_level(style_lower, 1):
            in_summary = bool(summary_re.search(raw))
            continue

        if _is_heading_level(style_lower, 2):
            in_summary = False
            continue

        if not in_summary:
            continue

        text = raw.strip()
        if text and _matches_any_substring(style_lower, body_tokens):
            blocks.append(EditableBlock(id=len(blocks), text=text))

    return blocks


def extract_editable_blocks_from_path(docx_path: Path, settings: Settings) -> list[EditableBlock]:
    """Load ``docx_path`` and return editable blocks with stable integer ids."""
    path = docx_path.resolve()
    if not path.is_file():
        raise DocxPipelineError(f"DOCX not found: {path}")
    document = Document(str(path))
    paragraphs = _editable_paragraph_list(document, settings)
    return [EditableBlock(id=i, text=(p.text or "")) for i, p in enumerate(paragraphs)]


def extract_job_groups_from_path(
    docx_path: Path,
    settings: Settings,
    *,
    start_id: int = 0,
) -> list[JobGroup]:
    """
    Load ``docx_path`` and return editable blocks grouped by job entry.

    ``start_id`` offsets all block ids so they are globally sequential when
    summary blocks (assigned ids 0..S-1) are extracted first and job groups
    are extracted with ``start_id=S``.  This ensures revision ids align with
    the paragraph indices produced by ``iter_editable_paragraphs``.
    """
    path = docx_path.resolve()
    if not path.is_file():
        raise DocxPipelineError(f"DOCX not found: {path}")
    document = Document(str(path))

    heading_re = settings.editable_section_heading_regex
    list_tokens = settings.editable_list_style_tokens
    body_tokens = settings.editable_body_style_tokens
    job_level = settings.job_entry_heading_level

    max_groups = settings.max_job_groups

    groups: list[JobGroup] = []
    current_heading: str = ""
    current_blocks: list[EditableBlock] = []
    block_counter = start_id
    section_open = False
    job_counts = 0  # number of job-entry headings seen so far

    def _flush() -> None:
        nonlocal current_heading, current_blocks
        if current_blocks:
            groups.append(
                JobGroup(
                    job_index=len(groups),
                    heading=current_heading,
                    blocks=current_blocks[:],
                )
            )
        current_blocks = []
        current_heading = ""

    for paragraph in document.paragraphs:
        style_lower = _style_lower(paragraph)
        raw = paragraph.text or ""

        if _is_heading_level(style_lower, 1):
            _flush()
            section_open = False
            continue

        if _is_heading_level(style_lower, 2):
            if job_level == 2:
                # Job entries are Heading 2 — each H2 is a new job group.
                _flush()
                current_heading = raw.strip()
                section_open = True
                job_counts += 1
            else:
                # Standard two-tier layout: H2 is the section opener (e.g. "Experience"),
                # individual job entries appear at a deeper heading level.
                section_open = bool(heading_re.search(raw))
            continue

        # Only reached when job_level > 2.
        if job_level > 2 and _is_heading_level(style_lower, job_level) and section_open:
            _flush()
            current_heading = raw.strip()
            job_counts += 1
            continue

        text = raw.strip()
        if not text:
            continue

        # Only capture bullets for the first max_groups job entries.
        if job_counts > max_groups:
            continue

        if _matches_any_substring(style_lower, list_tokens):
            if section_open:
                current_blocks.append(EditableBlock(id=block_counter, text=text))
                block_counter += 1
            continue

        if section_open and _matches_any_substring(style_lower, body_tokens):
            current_blocks.append(EditableBlock(id=block_counter, text=text))
            block_counter += 1

    _flush()
    return groups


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
