from __future__ import annotations

from pathlib import Path

import pdfplumber


def extract_text_from_pdf(pdf_path: Path) -> str:
    """
    Best-effort text extraction for digitally generated PDFs.
    If the PDF is image-based, this will typically return an empty string.
    """
    try:
        with pdfplumber.open(str(pdf_path)) as pdf:
            parts: list[str] = []
            for page in pdf.pages:
                txt = page.extract_text() or ""
                parts.append(txt)
            return "\n".join(parts).strip()
    except Exception:
        # Keep extraction pipeline resilient.
        return ""

