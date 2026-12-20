"""
Test setup: a throw-away data folder (fresh SQLite database migrated with Alembic),
synchronous processing and no animation delay. Run from backend/:   pytest -v
"""
import io
import os
import shutil
import tempfile

import pytest

TMP = tempfile.mkdtemp(prefix="lexora-test-")
os.environ.update(DATA_DIR=TMP, PROCESS_SYNC="true", STEP_DELAY="0", ENVIRONMENT="development", SMTP_HOST="",
                  EMAIL_PROVIDER="auto", BREVO_API_KEY="", RESEND_API_KEY="",   # tests never send real e-mail
                  JWT_SECRET="test-secret-key-for-pytest-only-0123456789", DATABASE_URL="",
                  BOOTSTRAP_ADMIN_EMAIL="admin@lexora-demo.in", BOOTSTRAP_ADMIN_PASSWORD="Admin@12345",
                  BOOTSTRAP_ADMIN_NAME="Dr. M. Priya", BOOTSTRAP_ADMIN_ROLE="admin", LOG_LEVEL="WARNING",
                  RATE_LIMIT_ENABLED="false", OCR_ENHANCE="true", LLM_PROVIDER="none", EMBED_PROVIDER="none")
CLIENT = {"X-Lexora-Client": "web"}
EMP_PASSWORD = "Employee@123"

INVOICE_TEXT = """TAX INVOICE
INV-2025-10001
Invoice No: INV-2025-10001
Invoice Date: 05/03/2025
Due Date: 04/04/2025
PO Number: PO-41234
Payment Terms: Net 30 days
Seller: Nimbus Systems Pvt Ltd
Seller GSTIN: 29ABCDE1234F1Z5
Bill To: TechCorp India Pvt Ltd
LINE ITEMS
1  Laptop - 14in i5 16GB  8471  1  Rs. 10,000.00  Rs. 10,000.00
TAX SUMMARY
Sub Total  Rs. 10,000.00
CGST @ 9%  Rs. 900.00
SGST @ 9%  Rs. 900.00
Grand Total  Rs. 11,800.00
Please quote INV-2025-10001 in all payment correspondence. Interest @ 18% p.a. on late payment.
For Nimbus Systems Pvt Ltd - Authorised Signatory"""

LEAVE_TEXT = """LEAVE APPLICATION FORM
LV-70001
EMPLOYEE DETAILS
Application No: LV-70001
Employee Name: Priya Iyer
Employee ID: EMP1234
Department: Finance
Reporting Manager: Ravi Kumar
Date of Application: 10/02/2025
LEAVE DETAILS
Leave Type: Casual Leave
From Date: 12/02/2025
To Date: 13/02/2025
Number of Days: 2
Reason: Personal work
Medical Certificate Attached: N/A
LEAVE BALANCE
Leave Type  Entitled  Availed  Balance
Casual Leave  8  2  6
DECLARATION
I hereby declare that the information given above is true.
Employee Signature: Priya    Date: 10/02/2025"""

UNRELATED_TEXT = ("The monsoon arrived early this year and the farmers in the valley were glad. Children played in "
                  "the puddles while the old banyan tree swayed. Nobody could remember a greener season.")


def make_pdf(text: str) -> bytes:
    fitz = pytest.importorskip("pymupdf")
    doc = fitz.open()
    page = doc.new_page()
    y = 50
    for line in text.splitlines():
        page.insert_text((50, y), line, fontsize=10)
        y += 14
    return doc.tobytes()


def make_docx(text: str) -> bytes:
    docx = pytest.importorskip("docx")
    d = docx.Document()
    for line in text.splitlines():
        d.add_paragraph(line)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def make_scanned_pdf(text: str) -> bytes:
    fitz = pytest.importorskip("pymupdf")
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("L", (1700, 2200), 255)
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.load_default(size=30)
    except TypeError:
        font = ImageFont.load_default()
    y = 80
    for line in text.splitlines():
        draw.text((80, y), line, fill=0, font=font)
        y += 44
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_image(page.rect, stream=buf.getvalue())
    return doc.tobytes()


def tesseract_available() -> bool:
    try:
        import pytesseract
        pytesseract.get_tesseract_version()
        return True
    except Exception:
        return False


def login(client, email, password, portal="employee"):
    r = client.post("/api/auth/login", json={"email": email, "password": password, "portal": portal})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def upload(client, headers, name, data, mime="application/octet-stream"):
    return client.post("/api/documents/upload", headers=headers, files=[("files", (name, data, mime))])


@pytest.fixture(scope="session")
def client():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        yield c
    shutil.rmtree(TMP, ignore_errors=True)


@pytest.fixture(scope="session")
def admin(client):
    return login(client, "admin@lexora-demo.in", "Admin@12345", "admin")


@pytest.fixture(scope="session")
def employees(client, admin):
    """Created through the admin API - nothing is seeded automatically."""
    for name, email, dep in (("R J Jaya Dharshani", "jaya@lexora-demo.in", "Finance"),
                             ("S Subhiksha", "subhiksha@lexora-demo.in", "Human Resources")):
        r = client.post("/api/users", headers=admin, json={"name": name, "email": email, "password": EMP_PASSWORD,
                                                            "department": dep, "role": "employee"})
        assert r.status_code in (201, 409), r.text
    return True


@pytest.fixture(scope="session")
def jaya(client, employees):
    return login(client, "jaya@lexora-demo.in", EMP_PASSWORD)


@pytest.fixture(scope="session")
def subhiksha(client, employees):
    return login(client, "subhiksha@lexora-demo.in", EMP_PASSWORD)


@pytest.fixture(scope="session")
def admin2(client, admin):
    """A second administrator, for the two-person rule on training examples."""
    r = client.post("/api/users", headers=admin, json={"name": "K Second Admin", "email": "admin2@lexora-demo.in",
                                                        "password": "Admin2@12345", "role": "admin"})
    assert r.status_code in (201, 409), r.text
    return login(client, "admin2@lexora-demo.in", "Admin2@12345", "admin")
