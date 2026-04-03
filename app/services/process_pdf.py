from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, List, Tuple

from app.schemas import ExtractedResult, HeaderRaw, PositionRaw, Warning
from app.services.extraction.parse_header import parse_header
from app.services.extraction.parse_positions import parse_positions
from app.services.mapping.apply_mapping import apply_mapping
from app.services.output.text_export import export_mapped_txt
from app.services.pdf.extract_text import extract_text_from_pdf
from app.services.ocr.ocr_engine import ocr_pdf_words


def _have_minimum_markers(text: str) -> bool:
    # Very lightweight validation to decide whether pdfplumber text is useful.
    required_markers = ["Liefer", "Liefertermin", "Breite", "Höhe", "Bemerkung", "Stück", "Rollladen", "Antrieb"]
    found = sum(1 for m in required_markers if m.lower() in text.lower())
    return found >= 2


def process_pdf(pdf_path: Path) -> Tuple[ExtractedResult, Dict]:
    warnings: List[Warning] = []

    # 1) Try fast text extraction first.
    raw_text = extract_text_from_pdf(pdf_path)

    def _ocr_and_parse() -> ExtractedResult:
        base_dpi = int(os.environ.get("OCR_DPI", "250"))
        base_scale = float(os.environ.get("OCR_SCALE", "2.0"))

        # A small adaptive set: try the assessment PDF format in several OCR qualities.
        # Stop early once we successfully extract at least one position row.
        attempts = [
            (base_dpi, base_scale),
            (base_dpi, base_scale * 1.2),
            (base_dpi + 40, base_scale * 1.2),
            (base_dpi, base_scale * 1.5),
            (base_dpi + 40, base_scale * 1.5),
        ]

        best_header = None
        best_positions: List[PositionRaw] = []
        found_positions = False

        for dpi, scale in attempts:
            ocr_data = ocr_pdf_words(pdf_path, dpi=dpi, scale=scale)
            header = parse_header(ocr_data)
            positions = parse_positions(ocr_data, header)

            # Keep the "best" header seen so far (especially for Antrieb -> IO/SMI).
            if best_header is None:
                best_header = header
            else:
                if not (best_header.antrieb_raw or "") and (header.antrieb_raw or ""):
                    best_header = header

            if len(positions) > 0:
                best_positions = positions
                found_positions = True

            # Stop early once we have both: at least one position row AND
            # a non-empty Antrieb header (IO/SMI). This keeps OCR time bounded.
            if found_positions and (best_header.antrieb_raw or ""):
                break

        # If we got positions, use the best header from any attempt (may be different OCR scale).
        # Otherwise, fall back to the last parsed header.
        if best_positions:
            return ExtractedResult(header=best_header or HeaderRaw(), position=best_positions, warnings=[])

        # No positions found.
        return ExtractedResult(header=best_header or HeaderRaw(), position=[], warnings=[])

    if not _have_minimum_markers(raw_text):
        # 2) OCR fallback (for scanned/image PDFs).
        extracted = _ocr_and_parse()
    else:
        # 3) Parse from text first; if it fails to extract positions, still fall back to OCR.
        extracted = _parse_from_text(raw_text)
        if len(extracted.position) == 0:
            extracted = _ocr_and_parse()

    if len(extracted.position) == 0:
        warnings.append(Warning(message="No position rows were extracted. Output may be incomplete."))
        extracted.warnings = warnings

    # 4) Apply mapping rules immediately after extraction.
    mapped = apply_mapping(extracted)
    mapped_txt = export_mapped_txt(mapped)
    mapped["__txt__"] = mapped_txt

    return extracted, mapped


def _parse_from_ocr(ocr_data) -> ExtractedResult:
    header = parse_header(ocr_data)
    position = parse_positions(ocr_data, header)
    return ExtractedResult(header=header, position=position, warnings=[])


def _parse_from_text(raw_text: str) -> ExtractedResult:
    # Reuse OCR parsing functions by passing a minimal "ocr-like" object.
    ocr_like = {"text": raw_text, "words": []}
    header = parse_header(ocr_like)
    position = parse_positions(ocr_like, header)
    return ExtractedResult(header=header, position=position, warnings=[])

