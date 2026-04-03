from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse


router = APIRouter()


@router.get("/download/{job_id}")
def download(job_id: str) -> FileResponse:
    base_dir = Path(__file__).resolve().parent.parent
    output_dir = base_dir / "data" / "outputs"
    output_path = output_dir / f"{job_id}.txt"

    if not output_path.exists():
        raise HTTPException(status_code=404, detail="Output not found for this job id.")

    return FileResponse(path=str(output_path), filename=output_path.name, media_type="text/plain")

