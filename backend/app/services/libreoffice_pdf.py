"""Convert DOCX to PDF using LibreOffice headless CLI."""

from __future__ import annotations

import subprocess
from pathlib import Path


class LibreOfficePdfError(Exception):
    """Raised when LibreOffice fails to produce the expected PDF."""


def _stderr_tail(data: bytes | None, *, max_chars: int = 2000) -> str:
    if not data:
        return ""
    text = data.decode(errors="replace").strip()
    if len(text) <= max_chars:
        return text
    return f"...{text[-max_chars:]}"


def convert_docx_to_pdf(
    docx_path: Path,
    pdf_path: Path,
    *,
    soffice_executable: str = "soffice",
    timeout: int = 120,
) -> None:
    """Run LibreOffice to write ``pdf_path`` from ``docx_path``.

    LibreOffice writes ``<stem>.pdf`` into ``--outdir``; ``pdf_path`` must match
    ``docx_path.with_suffix(".pdf")`` for the same stem and parent directory.
    """
    docx_path = docx_path.resolve()
    pdf_path = pdf_path.resolve()
    expected = docx_path.with_suffix(".pdf")
    if pdf_path != expected:
        raise LibreOfficePdfError(
            f"pdf_path must be {expected} (same directory and stem as docx_path); got {pdf_path}"
        )

    out_dir = str(docx_path.parent)
    argv = [
        soffice_executable,
        "--headless",
        "--nologo",
        "--nofirststartwizard",
        "--convert-to",
        "pdf",
        "--outdir",
        out_dir,
        str(docx_path),
    ]

    try:
        completed = subprocess.run(
            argv,
            check=True,
            capture_output=True,
            timeout=timeout,
        )
    except FileNotFoundError as e:
        raise LibreOfficePdfError(
            f"LibreOffice executable not found ({soffice_executable!r}). "
            "Install LibreOffice or set LIBREOFFICE_SOFFICE to the full path to soffice."
        ) from e
    except subprocess.TimeoutExpired as e:
        tail = _stderr_tail(e.stderr)
        detail = f" stderr: {tail}" if tail else ""
        raise LibreOfficePdfError(
            f"LibreOffice PDF conversion timed out after {timeout}s.{detail}"
        ) from e
    except subprocess.CalledProcessError as e:
        tail = _stderr_tail(e.stderr)
        detail = f"\n{tail}" if tail else ""
        raise LibreOfficePdfError(
            f"LibreOffice PDF conversion failed (exit {e.returncode}).{detail}"
        ) from e

    if not pdf_path.is_file():
        stderr = _stderr_tail(completed.stderr)
        detail = f"\n{stderr}" if stderr else ""
        raise LibreOfficePdfError(
            f"LibreOffice reported success but PDF is missing at {pdf_path}.{detail}"
        )
