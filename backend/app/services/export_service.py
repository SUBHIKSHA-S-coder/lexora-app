"""
app/services/export_service.py
The documents list as an Excel workbook or a PDF report, built with what Lexora already ships:
the standard library only: a workbook is zipped XML, and the PDF is written directly (standard fonts, text, lines).
No new dependencies.
"""
import io
import zipfile
from collections import Counter
from datetime import datetime, timezone
from xml.sax.saxutils import escape

HEADERS = ["ID", "Reference", "File", "Owner", "Type", "Sub-type", "Status", "Confidence", "Risk score",
           "Routed to", "Reasons", "Uploaded (UTC)", "Updated (UTC)"]


def _col(n: int) -> str:
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _cell(ref: str, v) -> str:
    if v is None or v == "":
        return f'<c r="{ref}"/>'
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return f'<c r="{ref}"><v>{v}</v></c>'
    text = escape(str(v)).replace("\x00", "")
    return f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>'


def to_xlsx(rows: list[list]) -> bytes:
    """A one-sheet workbook: bold, frozen header row and an auto-filter, which Excel and LibreOffice both open."""
    widths = [6, 18, 28, 18, 10, 18, 12, 11, 10, 18, 60, 20, 20]
    xml_rows = []
    for i, row in enumerate([HEADERS] + rows):
        cells = "".join(_cell(f"{_col(j)}{i + 1}", v) for j, v in enumerate(row))
        style = ' s="1"' if i == 0 else ""
        cells = cells.replace("<c ", f"<c{style} ") if style else cells
        xml_rows.append(f'<row r="{i + 1}">{cells}</row>')
    last = f"{_col(len(HEADERS) - 1)}{len(rows) + 1}"
    sheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        '</sheetView></sheetViews>'
        '<cols>' + "".join(f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>' for i, w in enumerate(widths)) + '</cols>'
        f'<sheetData>{"".join(xml_rows)}</sheetData><autoFilter ref="A1:{last}"/></worksheet>')
    files = {
        "[Content_Types].xml":
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            '</Types>',
        "_rels/.rels":
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            '</Relationships>',
        "xl/workbook.xml":
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Documents" sheetId="1" r:id="rId1"/></sheets>'
            '<definedNames><definedName name="_xlnm._FilterDatabase" localSheetId="0" hidden="1">'
            f"Documents!$A$1:${_col(len(HEADERS) - 1)}${len(rows) + 1}</definedName></definedNames></workbook>",
        "xl/_rels/workbook.xml.rels":
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
            '</Relationships>',
        "xl/styles.xml":
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
            '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
            '<borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs>'
            '<cellXfs count="2"><xf/><xf fontId="1" applyFont="1"/></cellXfs></styleSheet>',
        "xl/worksheets/sheet1.xml": sheet,
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


# Helvetica character widths (1/1000 em) for the printable ASCII range, from the standard Adobe font metrics,
# so columns can be cut to fit without a PDF library.
_HELV = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278] + [556] * 10 + [
    278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556,
    278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334,
    260, 334, 584]


def _width(text: str, size: float, bold: bool = False) -> float:
    w = sum(_HELV[ord(c) - 32] if 32 <= ord(c) < 127 else 556 for c in text)
    return w * size / 1000 * (1.06 if bold else 1)


def _pdf_text(text) -> str:
    t = str(text).encode("cp1252", "replace").decode("cp1252")
    return t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").replace("\r", " ").replace("\n", " ")


def to_pdf(rows: list[list], title: str, subtitle: str) -> bytes:
    """A printable A4 landscape report: counts by status and type, then one line per document.
    Written directly as PDF (two standard fonts, text, lines), so it needs no PDF library."""
    W, H, M = 842, 595, 36                 # A4 landscape, points
    navy, grey, ink, rule, band = "0.055 0.133 0.267", "0.35 0.40 0.51", "0.06 0.1 0.18", "0.88 0.90 0.93", "0.93 0.95 0.98"
    cols = [("Reference", 0, 120), ("Type", 120, 70), ("Status", 190, 80), ("Risk", 270, 36), ("Owner", 306, 110),
            ("Uploaded (UTC)", 416, 100), ("Main reason", 516, W - 2 * M - 516)]
    pages: list[list[str]] = []

    def text(ops, x, y, s, size=8.5, bold=False, color=ink):
        ops.append(f"BT /{'F2' if bold else 'F1'} {size} Tf {color} rg {x:.1f} {H - y:.1f} Td ({_pdf_text(s)}) Tj ET")

    def fit(s, width, size=8.5):
        s, cut = str(s if s not in (None, "") else "-"), False
        while len(s) > 1 and _width(s + ("..." if cut else ""), size) > width - 6:
            s, cut = s[:-1], True
        return s + ("..." if cut else "")

    def new_page(first):
        ops = []
        pages.append(ops)
        y = M
        if first:
            text(ops, M, y + 14, title, 18, True, navy)
            text(ops, M, y + 32, fit(subtitle, W - 2 * M, 9.5), 9.5, False, grey)
            y += 48
            status = Counter(r[6] for r in rows)
            types = Counter(r[4] or "unknown" for r in rows)
            text(ops, M, y + 10, f"Documents: {len(rows)}   " + "   ".join(
                f"{k.replace('_', ' ').title()}: {v}" for k, v in sorted(status.items())), 10, True, navy)
            text(ops, M, y + 25, "By type:   " + "   ".join(f"{k.title()}: {v}" for k, v in sorted(types.items())), 9.5, False, grey)
            y += 40
        ops.append(f"{band} rg {M} {H - y - 18} {W - 2 * M} 18 re f")
        for name, x, _ in cols:
            text(ops, M + x + 3, y + 12.5, name, 8.5, True, navy)
        return ops, y + 18

    ops, y = new_page(True)
    for r in rows:
        if y > H - M - 16:
            ops, y = new_page(False)
        values = [r[1] or r[2], r[4], (r[6] or "").replace("_", " ").title(), r[8], r[3],
                  str(r[11] or "")[:16].replace("T", " "), str(r[10] or "").split(" | ")[0]]
        for (_, x, w), v in zip(cols, values):
            text(ops, M + x + 3, y + 11, fit(v, w))
        y += 15
        ops.append(f"{rule} RG 0.5 w {M} {H - y} m {W - M} {H - y} l S")
    if not rows:
        text(ops, M + 3, y + 20, "No documents match these filters.", 10, False, grey)
    stamp = f"Lexora, generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC"
    for i, ops in enumerate(pages, 1):
        text(ops, M, H - 18, stamp, 8, False, grey)
        text(ops, W - M - 60, H - 18, f"Page {i} of {len(pages)}", 8, False, grey)

    # objects: 1 catalog, 2 page tree, 3-4 fonts, then a page and its content stream per page
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", None,
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"]
    kids = []
    for ops in pages:
        stream = "\n".join(ops).encode("cp1252", "replace")
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {W} {H}] "
                    f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {len(objs) + 2} 0 R >>")
        kids.append(len(objs))
        objs.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>"

    out = io.BytesIO()
    out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(out.tell())
        body = o if isinstance(o, bytes) else o.encode("latin-1")
        out.write(b"%d 0 obj\n" % i + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1))
    for off in offsets:
        out.write(b"%010d 00000 n \n" % off)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref))
    return out.getvalue()
