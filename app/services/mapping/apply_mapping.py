from __future__ import annotations

import re
from typing import Dict

from app.schemas import ExtractedResult


def apply_mapping(extracted: ExtractedResult) -> Dict:
    header = extracted.header
    positions = extracted.position

    # Header COL5: material mapping
    material_text = (header.material_raw or "").lower()
    if "silber" in material_text:
        col5 = "SILBER"
    elif "anthrazit" in material_text:
        col5 = "ANTHRAZIT"
    elif "weiß" in material_text or "weiss" in material_text:
        col5 = "WEISS"
    else:
        col5 = ""

    # Header COL9: Endleiste mapping by suffix
    end_raw = (header.endleiste_raw or "").strip()
    col9 = ""
    if re.search(r"9006$", end_raw):
        col9 = "hwf9006"
    elif re.search(r"7016$", end_raw):
        col9 = "hwf7016"
    elif re.search(r"9016$", end_raw):
        col9 = "hwf9016"

    # Header COL10: Antrieb mapping
    antrieb_raw = (header.antrieb_raw or "").upper()
    col10 = ""
    if "SMI" in antrieb_raw:
        col10 = "SMI"
    elif re.search(r"\bIO\b", antrieb_raw) or "IO" in antrieb_raw:
        col10 = "IO"

    header_cols: Dict[str, str] = {
        "COL1": header.lieferanschrift,
        "COL2": header.bv_id,
        "COL3": header.roll_number,
        "COL4": header.liefertermin,
        "COL5": col5,
        "COL6": header.musterhaus_konstruktion,
        "COL7": header.musterhaus_konstruktion_number,
        "COL8": header.aussenschurze,
        "COL9": col9,
        "COL10": col10,
        "COL11": header.stuck_total,
    }

    mapped_positions = []
    header_col10_lower = (header_cols.get("COL10", "") or "").lower()

    for i, p in enumerate(positions, start=1):
        l_has = "l" in (p.l_cell or "").lower()
        r_has = "r" in (p.r_cell or "").lower()

        col5_pos = "1" if l_has else "0"
        col6_pos = "1" if r_has else "0"

        antrieb_cell_lower = (p.antrieb_cell or "").lower()
        if "elektro" in antrieb_cell_lower and "io" in header_col10_lower:
            col7 = "1"
        elif "elektro" in antrieb_cell_lower and "smi" in header_col10_lower:
            col7 = "2"
        else:
            col7 = "0"

        bem_lower = (p.bemerkung_raw or "").lower()
        if "notkurbel" in bem_lower:
            col9_pos = "8"
        elif "rolladenkasten" in bem_lower:
            col9_pos = "Rolladenkasten"
        else:
            col9_pos = "0"

        col10_pos = (p.bemerkung_number_raw or "").strip()
        if not col10_pos:
            col10_pos = "0"

        mapped_positions.append(
            {
                "COL1": str(i),
                "COL2": p.stuck,
                "COL3": p.breite,
                "COL4": p.hoehe,
                "COL5": col5_pos,
                "COL6": col6_pos,
                "COL7": col7,
                "COL8": p.pos,
                "COL9": col9_pos,
                "COL10": col10_pos,
            }
        )

    return {"header": header_cols, "position": mapped_positions}

