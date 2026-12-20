"""
app/agents/extraction_agent.py
Agent 2 - text extraction.

  PDF   -> PyMuPDF text layer; if a page has (almost) no text it is a scan -> Tesseract OCR
  DOCX  -> python-docx (paragraphs and tables in reading order)
  image -> Tesseract OCR

Scans are read twice: once after light clean-up (the original method) and once after full
pre-processing (deskew, ruling-line removal, upscale; see app/utils/image_preprocess.py).
The reading from which more of the document's key fields can be extracted is kept; on a tie
the original reading wins. Measured on the 665 scanned images in the dataset, this raised the
correct-decision rate from 88.7% (see README for the current figure).
Also runs spaCy NER (organisations, people, money, dates) when spaCy is installed.
"""
import io
import os

from app.agents.base import Agent, AgentResult
from app.config import settings
from app.utils.field_extractor import extract_entities

try:
    import pymupdf as fitz  # PyMuPDF (the old "fitz" module name is deprecated)
except ImportError:  # pragma: no cover
    try:
        import fitz  # older PyMuPDF releases
    except ImportError:
        fitz = None
try:
    import pytesseract
    from PIL import Image, ImageFilter, ImageOps
except ImportError:  # pragma: no cover
    pytesseract = None
try:
    import docx
except ImportError:  # pragma: no cover
    docx = None

if pytesseract and settings.tesseract_cmd:
    pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd

# Tesseract's OpenMP threads busy-wait on many Windows laptops and can make one page take several seconds.
# One thread per Tesseract process gives the same text (checked on the dataset) and is usually faster for one page.
os.environ.setdefault("OMP_THREAD_LIMIT", "1")

OCR_CONFIG = "--psm 6"           # 'uniform block' keeps table rows together (tested on the dataset)
MIN_PAGE_TEXT = 40               # characters; below this a PDF page is treated as scanned


class ExtractionError(Exception):
    pass


def _ocr_basic(img) -> str:
    if pytesseract is None:
        raise ExtractionError("Tesseract / pytesseract is not installed, so scanned files cannot be read.")
    img = ImageOps.grayscale(img)
    if img.width < 1400:
        s = 1400 / img.width
        img = img.resize((int(img.width * s), int(img.height * s)), Image.Resampling.LANCZOS)
    img = ImageOps.autocontrast(img.filter(ImageFilter.MedianFilter(3)))
    try:
        return pytesseract.image_to_string(img, config=OCR_CONFIG)
    except pytesseract.TesseractNotFoundError as e:
        raise ExtractionError("The Tesseract OCR engine is not installed on this computer/server.") from e


def _reading_score(text: str) -> tuple[float, int]:
    """How much of the document's key information can be extracted from this reading."""
    from app.ml.predict import get_classifier          # lazy: avoids loading the model at import
    from app.utils.field_extractor import extract_fields
    try:
        category = get_classifier().predict(text)["category"]
    except Exception:  # noqa: BLE001
        return (0.0, len(text.split()))
    fields, _, completeness = extract_fields(category, text)
    found = sum(v not in (None, "", []) for v in fields.values())
    return (completeness, found)


def _reading_is_complete(text: str) -> bool:
    """True only when the basic reading already has every field the decision rules need, so a second,
    pre-processed pass could not change the decision. Any gap (a key field, a required field, the vendor GSTIN,
    the contract value) means the enhanced pass still runs."""
    from app.agents.decision_agent import missing_required   # lazy: avoids an import cycle
    from app.ml.predict import get_classifier
    from app.utils.field_extractor import extract_fields
    try:
        category = get_classifier().predict(text)["category"]
    except Exception:  # noqa: BLE001
        return False
    fields, _, completeness = extract_fields(category, text)
    if completeness < 1.0 or missing_required(category, fields):
        return False
    if category == "invoice" and not fields.get("vendor_gstin"):
        return False
    if category == "contract" and fields.get("annualised_value") is None:
        return False
    return True


def ocr_image(img, enhanced: bool | None = None) -> str:
    """OCR one page. With enhancement on, keep whichever of the two readings yields more key fields."""
    basic = _ocr_basic(img)
    if not (settings.ocr_enhance if enhanced is None else enhanced):
        return basic
    if _reading_is_complete(basic):
        # every field the rules need was already found, so the second, pre-processed pass (about 1.3 s a page)
        # cannot change the decision and is skipped. Measured on the 665 scans: see README "Processing speed".
        return basic
    from app.utils.image_preprocess import preprocess_for_ocr
    try:
        better = pytesseract.image_to_string(preprocess_for_ocr(img), config=OCR_CONFIG)
    except Exception:  # noqa: BLE001 - enhancement must never make a readable scan fail
        return basic
    return better if _reading_score(better) > _reading_score(basic) else basic


def extract_pdf(path: str) -> tuple[str, str, int]:
    if fitz is None:
        raise ExtractionError("PyMuPDF is not installed.")
    parts, ocr_pages = [], 0
    with fitz.open(path) as pdf:
        if pdf.needs_pass:
            raise ExtractionError("The PDF is password-protected.")
        for page in pdf:
            text = page.get_text("text")
            if len(text.strip()) < MIN_PAGE_TEXT:          # scanned page
                pix = page.get_pixmap(dpi=200)
                text = ocr_image(Image.open(io.BytesIO(pix.tobytes("png"))))
                ocr_pages += 1
            parts.append(text)
        n = len(pdf)
    method = "PyMuPDF" if not ocr_pages else ("Tesseract OCR (scanned PDF)" if ocr_pages == n else "PyMuPDF + OCR")
    return "\n".join(parts), method, n


def extract_docx(path: str) -> str:
    if docx is None:
        raise ExtractionError("python-docx is not installed.")
    d = docx.Document(path)
    out = []
    for block in d.element.body.iterchildren():
        tag = block.tag.split("}")[-1]
        if tag == "p":
            out.append("".join(n.text or "" for n in block.iter() if n.tag.endswith("}t")))
        elif tag == "tbl":
            for row in (r for r in block.iter() if r.tag.endswith("}tr")):
                cells = ["".join(n.text or "" for n in tc.iter() if n.tag.endswith("}t"))
                         for tc in row.iter() if tc.tag.endswith("}tc")]
                out.append("  ".join(c for c in cells if c))
    for sec in d.sections:
        out += [p.text for p in sec.footer.paragraphs]
    return "\n".join(out)


def extract_text(path: str, ext: str) -> tuple[str, str, int]:
    """-> (text, method, pages). Raises ExtractionError with a user-readable message."""
    if ext == ".pdf":
        return extract_pdf(path)
    if ext == ".docx":
        return extract_docx(path), "python-docx", 1
    if pytesseract is None:
        raise ExtractionError("Tesseract / pytesseract is not installed, so images cannot be read.")
    return ocr_image(Image.open(path)), "Tesseract OCR", 1


class ExtractionAgent(Agent):
    name = "Extraction Agent"
    stage = "extraction"

    def run(self, ctx):
        doc = ctx["document"]
        try:
            text, method, pages = extract_text(ctx["file_path"], doc.file_ext)
        except ExtractionError as e:
            return AgentResult(f"Could not read the file: {e}", {"error": str(e)}, success=False, stop=True)
        except Exception as e:  # corrupt file etc.
            return AgentResult("Could not read the file - it may be damaged", {"error": str(e)}, success=False, stop=True)
        words = len(text.split())
        ctx.update(text=text, extraction_method=method, entities=extract_entities(text))
        if words < 5:
            return AgentResult(f"Only {words} readable words found ({method})",
                               {"words": words, "method": method}, success=False, stop=True)
        return AgentResult(f"Read {words} words from {pages} page(s) using {method}",
                           {"words": words, "pages": pages, "method": method,
                            "entities": {k: v[:3] for k, v in ctx["entities"].items()}})
