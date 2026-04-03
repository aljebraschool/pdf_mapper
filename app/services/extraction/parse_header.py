from __future__ import annotations

import re
from typing import Any

from app.schemas import HeaderRaw


def _first_regex(text: str, patterns: list[str]) -> str:
    for pat in patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            return m.group(1) if m.groups() else m.group(0)
    return ""


def _around(text: str, needle: str, window: int = 200) -> str:
    idx = text.lower().find(needle.lower())
    if idx == -1:
        return ""
    return text[idx : idx + window]


def parse_header(ocr_data: Any) -> HeaderRaw:
    """
    Parse header fields from either:
    - OCR output: dict with keys {text, words}
    - pdfplumber text extraction: dict-like with key {text, words: []}
    """
    text = (ocr_data.get("text") or "").strip()
    if not text:
        return HeaderRaw()

    # Basic normalized view for keyword checks.
    normalized = text.replace("Weiss", "Weiß")

    lieferanschrift = ""
    # Best-effort: capture a company-like string near the label.
    m = re.search(r"Lieferanschrift\s*[:\-]?\s*([^\n\r]{0,120})", text, flags=re.IGNORECASE)
    if m:
        lieferanschrift = m.group(1).strip()
        # Stop if we accidentally captured another label.
        for stop in ["BV", "Roll", "Liefertermin", "Rollladen", "Musterhaus", "Endleiste", "Antrieb", "Stück"]:
            s_idx = lieferanschrift.lower().find(stop.lower())
            if s_idx > 0:
                lieferanschrift = lieferanschrift[:s_idx].strip()
                break

    bv_id = _first_regex(
        normalized,
        patterns=[
            r"\b([A-Z]\d{4}-\d{1,10})\b",  # e.g. U2025-30770
        ],
    )

    # Roll number: example looks like 0702260411 (10 digits).
    roll_number = ""
    roll_window = _around(normalized, "Roll", window=350) or normalized
    m = re.search(r"\b(\d{10,12})\b", roll_window)
    if m:
        roll_number = m.group(1)

    liefertermin = _first_regex(normalized, [r"\b(\d{1,2}\.\d{1,2}\.\d{4})\b"])

    material_raw = ""
    if re.search(r"Anthrazit", normalized, flags=re.IGNORECASE):
        material_raw = "Aluminium Anthrazit"
    elif re.search(r"Silber", normalized, flags=re.IGNORECASE):
        material_raw = "Aluminium Silber"
    elif re.search(r"Weiß|Weiss", normalized, flags=re.IGNORECASE):
        material_raw = "Aluminium Weiß"

    # Musterhaus Konstruktion: in the rule PDF example it's "Erhöht".
    musterhaus_konstruktion = ""
    if re.search(r"Erhöht|Erhoht", normalized, flags=re.IGNORECASE):
        musterhaus_konstruktion = "Erhöht"

    musterhaus_konstruktion_number = _first_regex(normalized, [r"\b(\d{3,4}er)\b"])

    aussenschurze = ""
    # OCR can split "140 mm Hartschaum" into fragments (e.g. "...140 ... Hartschaum mm").
    m = re.search(
        r"\b(\d+)\b(?:\s*Therm)?(?:\s*\w+)?(?:\s*mm)?\s*Hartschaum(?:\s*mm)?\b",
        normalized,
        flags=re.IGNORECASE,
    )
    if m:
        aussenschurze = f"{m.group(1)} mm Hartschaum"

    # Endleiste raw: rule is based on suffix 9006/7016/9016.
    endleiste_raw = ""
    m = re.search(r"\b([A-Za-z0-9_-]*?(9006|7016|9016))\b", normalized)
    if m:
        endleiste_raw = m.group(1)

    # Antrieb raw: rule is based on SMI vs IO.
    antrieb_raw = ""
    antrieb_window = _around(normalized, "Antrieb", window=260) or normalized
    if re.search(r"\bSMI\b", antrieb_window, flags=re.IGNORECASE):
        antrieb_raw = "SMI"
    elif re.search(r"\bIO\b|!O|I0|1O|10|I!|1!", antrieb_window, flags=re.IGNORECASE):
        antrieb_raw = "IO"

    stuck_total = ""
    # Prefer explicit Stück/Stuck patterns.
    m = re.search(r"(Stück|Stuck)\s*(?:gesamt|total)?\s*[:\-]?\s*(\d+)", normalized, flags=re.IGNORECASE)
    if m:
        stuck_total = m.group(2)
    else:
        # Fallback: "Gesamt <n>".
        m2 = re.search(r"\bGesamt\b\s*(\d+)", normalized, flags=re.IGNORECASE)
        if m2:
            stuck_total = m2.group(1)

    return HeaderRaw(
        lieferanschrift=lieferanschrift,
        bv_id=bv_id,
        roll_number=roll_number,
        liefertermin=liefertermin,
        material_raw=material_raw,
        musterhaus_konstruktion=musterhaus_konstruktion,
        musterhaus_konstruktion_number=musterhaus_konstruktion_number,
        aussenschurze=aussenschurze,
        endleiste_raw=endleiste_raw,
        antrieb_raw=antrieb_raw,
        stuck_total=stuck_total,
    )

