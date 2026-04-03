from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class Warning(BaseModel):
    message: str


class HeaderRaw(BaseModel):
    # Header fields extracted from the PDF/OCR (raw, not mapped).
    lieferanschrift: str = ""
    bv_id: str = ""
    roll_number: str = ""
    liefertermin: str = ""
    material_raw: str = ""
    musterhaus_konstruktion: str = ""
    musterhaus_konstruktion_number: str = ""
    aussenschurze: str = ""
    endleiste_raw: str = ""
    antrieb_raw: str = ""
    stuck_total: str = ""


class PositionRaw(BaseModel):
    pos: str = ""  # e.g. EG1, DG4
    breite: str = ""
    hoehe: str = ""
    l_cell: str = ""
    r_cell: str = ""
    antrieb_cell: str = ""
    bemerkung_raw: str = ""
    bemerkung_number_raw: str = ""
    stuck: str = ""


class ExtractedResult(BaseModel):
    header: HeaderRaw
    position: List[PositionRaw]
    warnings: List[Warning] = Field(default_factory=list)


class MappedResult(BaseModel):
    # Matches the required output columns as strings.
    header: Dict[str, str]  # keys: COL1..COL11
    position: List[Dict[str, str]]  # each dict keys: COL1..COL10


class ProcessResponse(BaseModel):
    job_id: str
    extracted: ExtractedResult
    mapped: MappedResult
    output_filename: str

