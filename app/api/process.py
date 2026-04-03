from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile

from app.schemas import ProcessResponse
from app.services.process_pdf import process_pdf


router = APIRouter()


@router.post("", response_model=ProcessResponse)
async def process(file: UploadFile = File(...)) -> ProcessResponse:
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Please upload a PDF file.")

    job_id = str(uuid.uuid4())
    base_dir = Path(__file__).resolve().parent.parent
    upload_dir = base_dir / "data" / "uploads"
    output_dir = base_dir / "data" / "outputs"
    upload_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    pdf_path = upload_dir / f"{job_id}.pdf"
    output_path = output_dir / f"{job_id}.txt"

    pdf_bytes = await file.read()
    pdf_path.write_bytes(pdf_bytes)

    extracted, mapped = process_pdf(pdf_path)

    output_path.write_text(mapped["__txt__"], encoding="utf-8")

    return ProcessResponse(
        job_id=job_id,
        extracted=extracted,
        mapped={k: v for k, v in mapped.items() if k != "__txt__"},
        output_filename=output_path.name,
    )

