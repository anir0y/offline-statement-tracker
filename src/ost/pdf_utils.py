from __future__ import annotations

from io import BytesIO
from pathlib import Path


class WrongPasswordError(Exception):
    """Raised when the supplied password cannot decrypt the PDF."""


def unlock_and_extract(path: Path, *, password: str | None) -> list[str]:
    """Decrypt a PDF (if needed) and return a list of per-page text strings.

    Lazy imports so the rest of the module graph (config loaders, models, db)
    can be exercised in environments where pikepdf/pdfplumber aren't installed.
    """
    import pikepdf  # noqa: PLC0415
    import pdfplumber  # noqa: PLC0415

    try:
        pdf = pikepdf.Pdf.open(path, password=password or "")
    except pikepdf.PasswordError as e:
        raise WrongPasswordError(str(e)) from e

    buf = BytesIO()
    pdf.save(buf)
    pdf.close()
    buf.seek(0)

    pages: list[str] = []
    with pdfplumber.open(buf) as doc:
        for page in doc.pages:
            pages.append(page.extract_text() or "")
    return pages
