from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from app.api.process import router as process_router
from app.api.download import router as download_router


def create_app() -> FastAPI:
    app = FastAPI(title="PDF Mapper", version="0.1.0")

    web_dir = Path(__file__).resolve().parent / "web"
    app.mount("/static", StaticFiles(directory=str(web_dir)), name="static")

    app.include_router(process_router, prefix="/api/process", tags=["process"])
    app.include_router(download_router, prefix="/api", tags=["download"])

    index_path = web_dir / "index.html"
    index_html = index_path.read_text(encoding="utf-8")

    @app.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        return HTMLResponse(index_html)

    return app


app = create_app()

