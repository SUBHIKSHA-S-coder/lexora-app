"""
app/ml/prepare_dataset.py
dataset/raw (PDF / DOCX / scanned PNG)  ->  dataset/processed/training_data.csv

Runs the SAME extraction code the Extraction Agent uses, so the model is trained
on exactly the kind of text it will see in production.

    cd backend
    python -m app.ml.prepare_dataset                 # all files (scans need Tesseract)
    python -m app.ml.prepare_dataset --no-scans      # PDF + DOCX only (fast)
"""
import argparse
import csv
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from app.config import PROJECT_DIR

RAW = PROJECT_DIR / "dataset" / "raw"
OUT = PROJECT_DIR / "dataset" / "processed" / "training_data.csv"
TYPES = ["invoice", "contract", "email", "leave", "report"]
FORMATS = {"pdf": "pdf", "docx": "docx", "scanned_image": "scan"}


def _read(job):
    from app.agents.extraction_agent import extract_text  # import inside the worker process
    path, label, fmt = job
    try:
        text, method, _ = extract_text(str(path), path.suffix.lower())
        return {"text": text, "label": label, "format": fmt, "file": str(path.relative_to(RAW)), "method": method}
    except Exception as e:  # noqa: BLE001
        return {"text": "", "label": label, "format": fmt, "file": str(path), "method": f"error: {e}"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", type=Path, default=RAW)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--no-scans", action="store_true")
    ap.add_argument("--workers", type=int, default=os.cpu_count())
    a = ap.parse_args()

    jobs = []
    for t in TYPES:
        for folder, fmt in FORMATS.items():
            if a.no_scans and fmt == "scan":
                continue
            jobs += [(p, t, fmt) for p in sorted((a.raw / t / folder).glob("*")) if p.is_file()]
    if not jobs:
        raise SystemExit(f"No files under {a.raw}. Expected <type>/pdf, <type>/docx, <type>/scanned_image.")
    print(f"Extracting text from {len(jobs)} files ...")
    with ProcessPoolExecutor(a.workers) as ex:
        rows = list(ex.map(_read, jobs, chunksize=8))
    good = [r for r in rows if r["text"].strip()]
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["text", "label", "format", "file", "method"])
        w.writeheader()
        w.writerows(good)
    print(f"Wrote {len(good)} rows to {a.out} ({len(rows) - len(good)} unreadable files skipped)")


if __name__ == "__main__":
    main()
