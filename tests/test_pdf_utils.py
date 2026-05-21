"""Tests for pdf_utils. Skipped if pikepdf + reportlab aren't installed."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pytest

pikepdf = pytest.importorskip("pikepdf")
reportlab_canvas = pytest.importorskip("reportlab.pdfgen.canvas")

from ost.pdf_utils import WrongPasswordError, unlock_and_extract  # noqa: E402


@pytest.fixture(scope="module")
def sample_protected_pdf(tmp_path_factory) -> Path:
    """Generate a single-page password-protected PDF at runtime."""
    buf = BytesIO()
    c = reportlab_canvas.Canvas(buf)
    c.drawString(100, 750, "HDFC BANK Statement A/C 50100123456789")
    c.drawString(100, 730, "Test fixture — synthetic data")
    c.save()
    src = pikepdf.Pdf.open(BytesIO(buf.getvalue()))
    out = tmp_path_factory.mktemp("pdfs") / "sample_protected.pdf"
    src.save(out, encryption=pikepdf.Encryption(owner="own", user="testpass", R=4))
    src.close()
    return out


def test_unlock_ok(sample_protected_pdf):
    pages = unlock_and_extract(sample_protected_pdf, password="testpass")
    assert any("HDFC BANK" in p for p in pages)


def test_wrong_password_raises(sample_protected_pdf):
    with pytest.raises(WrongPasswordError):
        unlock_and_extract(sample_protected_pdf, password="nope")
