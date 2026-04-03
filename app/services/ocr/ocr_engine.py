from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List

from pdf2image import convert_from_path
import pytesseract
from pytesseract import Output


@dataclass(frozen=True)
class OCRWord:
    text: str
    x_center: float
    y_center: float
    page: int
    conf: int


def _norm_word(s: str) -> str:
    s = (s or "").strip()
    # Normalize common OCR issues for German characters.
    s = re.sub(r"(?i)\bweiss\b", "Weiß", s)
    s = re.sub(r"(?i)\bhöhe\b", "Höhe", s)
    s = s.replace("\u2011", "-")  # non-breaking hyphen
    # Collapse whitespace.
    s = re.sub(r"\s+", " ", s).strip()
    return s


def ocr_pdf_words(
    pdf_path: Path,
    *,
    dpi: int | None = None,
    lang: str = "deu+eng",
    scale: float | None = None,
) -> Dict[str, Any]:
    """
    OCR the PDF into a flat word list with approximate coordinates.

    Note: We keep this output simple so parsing can use either:
    - word-level keyword search (for header fields)
    - word-level clustering (for position rows)
    """
    # Default DPI chosen for this assessment PDF format (OCR quality vs speed).
    dpi = dpi or int(os.environ.get("OCR_DPI", "250"))

    # pdf2image can be slow; keep defaults conservative.
    images = convert_from_path(str(pdf_path), dpi=dpi)

    words: List[OCRWord] = []

    # Simple image enhancement to improve OCR on scanned/low-quality PDFs.
    from PIL import Image, ImageFilter, ImageOps

    ocr_scale = float(scale if scale is not None else os.environ.get("OCR_SCALE", "2.0"))
    tesseract_config = os.environ.get("TESSERACT_CONFIG", "--oem 1 --psm 6")

    def preprocess(image: Image.Image) -> Image.Image:
        # Grayscale + contrast + mild denoise then upscale.
        img = image.convert("L")
        img = ImageOps.autocontrast(img)
        img = img.filter(ImageFilter.MedianFilter(size=3))
        if ocr_scale and ocr_scale != 1.0:
            w, h = img.size
            img = img.resize((int(w * ocr_scale), int(h * ocr_scale)))
        return img

    for page_index, img in enumerate(images, start=1):
        img = preprocess(img)
        try:
            data = pytesseract.image_to_data(
                img,
                output_type=Output.DICT,
                lang=lang,
                config=tesseract_config,
            )
        except RuntimeError:
            # Common case: language pack missing (e.g., no `deu` locally).
            data = pytesseract.image_to_data(
                img,
                output_type=Output.DICT,
                lang="eng",
                config=tesseract_config,
            )

        n = len(data.get("text", []))
        for i in range(n):
            raw_text = data["text"][i]
            if not raw_text or not raw_text.strip():
                continue

            left = float(data["left"][i])
            top = float(data["top"][i])
            width = float(data["width"][i])
            height = float(data["height"][i])

            conf_str = data.get("conf", ["-1"])[i]
            try:
                conf = int(float(conf_str))
            except Exception:
                conf = -1

            text = _norm_word(raw_text)
            if not text:
                continue

            words.append(
                OCRWord(
                    text=text,
                    x_center=left + width / 2.0,
                    y_center=top + height / 2.0,
                    page=page_index,
                    conf=conf,
                )
            )

    # Reading order: by page, then y, then x.
    words_sorted = sorted(words, key=lambda w: (w.page, w.y_center, w.x_center))
    full_text = " ".join(w.text for w in words_sorted).strip()

    return {"text": full_text, "words": words_sorted}

