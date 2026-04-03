# PDF Mapper

FastAPI app that:
1) Uploads a PDF
2) Extracts header + position fields (OCR fallback included)
3) Applies the provided mapping rules
4) Exports the mapped result as a downloadable `.txt`

## How to run (Docker)

Build the image:

```bash
docker build -t pdf-mapper:latest .
```

Run the container:

```bash
docker run --rm -p 8000:8000 pdf-mapper:latest
```

Test the upload API:

```bash
curl -X POST -F "file=@FILE\ 1.pdf" http://localhost:8000/api/process
```

docker pull command (after publishing the image):

```bash
docker pull <your-dockerhub-username>/pdf-mapper:latest
```

## Web UI

Open:

`http://localhost:8000/`

Upload a PDF and download the mapped `.txt`.

## Notes on robustness / defense-friendly explanation

- The backend tries `pdfplumber` first (fast path).
- If required markers are missing, it falls back to OCR using `pdf2image` + `pytesseract`.
- Mapping is implemented as a deterministic, rule-based function that matches the columns described in `AI Assessment mapping rule.pdf`.

