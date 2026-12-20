"""
app/utils/field_extractor.py
Rule-based key-information extraction (regex over "Label: value" layouts)
+ optional spaCy NER for organisations, people, money and dates.

Works on text from PyMuPDF / pypdf (label and value on separate lines),
python-docx (same line) and Tesseract OCR (noisy separators like '|' or '_').
"""
import re
from datetime import datetime

from app.utils.text_preprocessing import get_nlp

_SEP = r"[\s:|_;\.]*"
# the whole number after the currency, separators included, so OCR damage ("1,27.910.00") is seen, not cut short
MONEY = r"(?:Rs[.,]?|INR|₹)\s*(\d[\d,.:]*\d|\d)"
_MON = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*"
DATE = r"(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{1,2}[ -]" + _MON + r",?[ -]\d{4})"
GSTIN = r"\b(\d{2}[A-Z]{5}\d{4}[A-Z][A-Z0-9]Z[A-Z0-9])\b"


# ── low-level helpers ────────────────────────────────────────────────────────
_LABEL_LINE = re.compile(r"^[\s|]*[A-Z][A-Za-z /()]{2,30}:")


def has_label(text, label):
    return re.search(r"(?im)^\W*" + re.escape(label).replace(r"\ ", r"\s+"), text) is not None


def kv(text, *labels, blank_if_label=False):
    """Value that follows any of the labels (same line, or the next line).
    Pass 1 needs a ':' / '|' separator (avoids matching headings such as 'SELLER / BUYER');
    pass 2 accepts a missing separator (OCR often drops the colon);
    pass 3 finds a label that starts a second column on a line ("Prepared by: A     Reviewed by: B")."""
    passes = ((r"(?im)^\W*", r"\s*[:|;]"), (r"(?im)^\W*", r"\s*[:|_;]?"), (r"(?im)(?:\s{3,}|\t)", r"\s*[:|;]"))
    for start, sep in passes:
        for label in labels:
            pat = re.compile(start + re.escape(label).replace(r"\ ", r"\s+") + sep + r"[ \t|:]*(.*)$")
            m = pat.search(text)
            if not m:
                continue
            raw = m.group(1)
            if not raw.strip(" |:\t"):                 # value on the following line
                rest = text[m.end():].lstrip("\n")
                raw = rest.split("\n", 1)[0] if rest else ""
                if blank_if_label and _LABEL_LINE.match(raw):   # next line is another label -> blank field
                    return ""
            if re.search(r"_{3,}", raw):                 # blank form field: ________
                return ""
            val = re.split(r"\s{3,}|\t", raw.strip(" |:_\t"))[0].strip(" |:_\t")   # next column starts
            if val in ("-", "—"):
                return ""
            if val.startswith("/"):                     # matched a heading such as "SELLER / BUYER"
                continue
            if val:
                return val
    return ""


def money_after(text, *labels):
    for label in labels:
        m = re.search(re.escape(label).replace(r"\ ", r"\s+") + r"[^\n]*?\n?[^\n]*?" + MONEY, text, re.I)
        if m:
            own_line = m.group(0).split("\n")[0]
            if "\n" in m.group(0) and re.search(r"\d", own_line[len(label):]):
                # the label's own line has a (damaged) number: the amount on the next line belongs to the next
                # field ("Sub Total R8 4,05,330000" must not become the IGST amount below it)
                return None
            v = to_float(m.group(1))
            # "-Rs. 2,675.00": a negative total must stay negative (it is a reason to reject, not a valid amount)
            negative = re.search(r"-\s*(?:Rs\.?|INR|₹)\s*[\d,.]+$", m.group(0))
            return -v if negative and v is not None else v
    return None


def parse_amount(s) -> float | None:
    """An amount as printed, read safely. OCR often swaps separators: "1,27.910.00", "2.22.400.00", "82:840.00" and
    "2.50,000.00" are read as 1,27,910.00 / 2,22,400.00 / 82,840.00 / 2,50,000.00 - the last separator before one or
    two final digits is the decimal point, every other one must split the digits into valid groups (Indian
    1,23,45,678 or Western 12,345,678). Anything else ("2,29,6", "4,05,330000") is None: unreadable, so the
    document goes to a person instead of an amount far too small (or too large) being used."""
    tok = str(s or "").strip().rstrip(".,:")
    if not re.fullmatch(r"\d[\d,.:]*", tok):
        return None
    if re.fullmatch(r"\d+,\d{1,2}", tok):
        return None            # "60,09": paise are printed after a dot, so this is a damaged "60,094.80", not Rs 60.09
    m = re.fullmatch(r"(.*\d)[.,:](\d{1,2})", tok)
    whole, paise = (m.group(1), m.group(2)) if m and re.search(r"[.,:]", tok) else (tok, "")
    groups = re.split(r"[.,:]", whole)
    if len(groups) > 1:
        head, rest = groups[0], groups[1:]
        indian = 1 <= len(head) <= 2 and all(len(g) == 2 for g in rest[:-1]) and len(rest[-1]) == 3
        western = 1 <= len(head) <= 3 and all(len(g) == 3 for g in rest)
        if not (indian or western):
            return None
    return float("".join(groups) + (f".{paise}" if paise else ""))


def well_formed_amount(s: str) -> bool:
    """True if parse_amount can read it (kept for the contract rule)."""
    return parse_amount(s) is not None


def amount_after(text, *labels):
    """Money after a label; also plain numbers with paise ("Total Invoice Value   50,150.00")."""
    v = money_after(text, *labels)
    if v is not None:
        return v
    for label in labels:
        m = re.search(r"(?im)^\W*" + re.escape(label).replace(r"\ ", r"\s+") + r"\b[^\n\d]*?([\d,]+\.\d{2})\s*$", text)
        if m:
            return to_float(m.group(1))
    return None


def ident(value):
    """A labelled value only counts as a document number if it looks like one: has a digit, at least three
    letters/digits, and is not the next field's label (an empty "PO Number:" must stay empty)."""
    v = (value or "").strip()
    if ":" in v or not re.search(r"\d", v) or len(re.sub(r"\W", "", v)) < 3:
        return ""
    return v.split()[0]


def date_kv(text, *labels):
    """First labelled value that is a readable date (so 'From: Priya <mail>' is not taken as a date)."""
    for label in labels:
        v = kv(text, label)
        if parse_date(v):
            return v
    return ""


def last_int(s):
    nums = re.findall(r"\b\d{1,3}\b", s or "")
    return int(nums[-1]) if nums else None


def to_float(s):
    if isinstance(s, str) and re.search(r"\d[.,:]\d", s):
        return parse_amount(s)                 # printed amounts: separators checked, see parse_amount
    try:
        return float(str(s).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def to_int(s):
    m = re.search(r"\d+", str(s or ""))
    return int(m.group()) if m else None


def parse_date(s):
    m = re.search(DATE, s or "")
    if not m:
        return None
    raw = re.sub(r"\s+", " ", m.group(1).replace(",", "")).replace("Sept", "Sep")
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y", "%d.%m.%y",
                "%d-%b-%Y", "%d %b %Y", "%d-%B-%Y", "%d %B %Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            pass
    return None


def first(pattern, text, flags=re.I, group=1):
    m = re.search(pattern, text, flags)
    return m.group(group).strip() if m else ""


# ── per-type extractors ──────────────────────────────────────────────────────
# OCR confuses look-alike characters; a GSTIN says which positions are digits and which are letters
_TO_DIGIT = str.maketrans({"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "Z": "2", "S": "5", "B": "8", "G": "6"})
_TO_LETTER = str.maketrans({"0": "O", "1": "I", "2": "Z", "5": "S", "8": "B", "6": "G"})
_GSTIN_SHAPE = "DDLLLLLDDDDLXZX"          # D digit, L letter, Z the letter Z, X letter or digit


def repair_gstin(raw: str) -> str:
    """Fix OCR look-alikes by position ("O7LMUFQI763Q1ZW" -> "07LMUFQ1763Q1ZW"). "" if it still is not a GSTIN.
    Real GSTINs also end in a check character; the dataset's are random, so it is not checked here."""
    raw = raw.upper()
    if len(raw) != 15:
        return ""
    out = []
    for ch, kind in zip(raw, _GSTIN_SHAPE):
        if kind == "D":
            ch = ch.translate(_TO_DIGIT)
        elif kind == "L":
            ch = ch.translate(_TO_LETTER)
        elif kind == "Z" and ch == "2":
            ch = "Z"
        out.append(ch)
    if out[12] in ("I", "L"):              # 13th: entity number, almost always 1 ("1ZX" read as "IZX")
        out[12] = "1"
    g = "".join(out)
    return g if re.fullmatch(r"\d{2}[A-Z]{5}\d{4}[A-Z][A-Z0-9]Z[A-Z0-9]", g) else ""


def _seller_gstin(t):
    """The value on the 'Seller GSTIN' line (spaces and table bars removed), repaired. Only that line, or a next
    line holding nothing but the number (PDF text): a blank '-' must never pick up the buyer's GSTIN below it."""
    m = re.search(r"Seller\s+GSTIN\s*[:|;]?([^\n]*)(?:\n([^\n]*))?", t, re.I)
    if not m:
        return ""
    cand = m.group(1)
    nxt = (m.group(2) or "").strip(" |")
    if not re.sub(r"[\W_]", "", cand) and re.fullmatch(r"[A-Za-z0-9 ]{15,17}", nxt):
        cand = nxt
    raw = re.sub(r"[^A-Za-z0-9]", "", cand)
    return repair_gstin(raw[:15]) if len(raw) >= 15 else ""


def _vendor_gstin(t):
    """A GSTIN that is not on a buyer / bill-to line is the supplier's (letterheads often say just 'GSTIN')."""
    lines = t.splitlines()
    for i, line in enumerate(lines):
        m = re.search(GSTIN, line)
        if not m:
            continue
        before = line[:m.start()]
        if not before.strip(" :|\t") and i:          # label on the line above (PDF text): "Buyer GSTIN:\n29AA..."
            before = lines[i - 1]
        if not re.search(r"buyer|bill(ed)?\s*to|recipient|customer|consignee|ship\s*to|client", before, re.I):
            return m.group(1)
    return ""


def extract_invoice(t):
    f = {
        "invoice_no": first(r"(INV-\d{4}-\d+|INV[-/ ]?\d{3,})", t)
                      or ident(kv(t, "Invoice No", "Invoice Number", "Invoice #", "Inv. No.", "Inv No", "Bill No",
                                  blank_if_label=True)),
        "invoice_date": date_kv(t, "Invoice Date", "Inv. Date", "Inv Date", "Dated", "Date of Invoice", "Bill Date", "Date"),
        "due_date": date_kv(t, "Due Date", "Due on", "Due by", "Payment due", "Payment Due Date"),
        "po_number": first(r"(PO-\d{4,})", t) or ident(kv(t, "PO Number", "PO No", "P.O. No", "Purchase Order",
                                                             "Buyer's Order No.", "Buyer's Order No", "Customer PO",
                                                             "Your PO", blank_if_label=True)),
        "vendor": kv(t, "Seller", "Vendor", "From", "Supplier"),
        "vendor_gstin": _seller_gstin(t) or _vendor_gstin(t),
        "subtotal": amount_after(t, "Sub Total", "Subtotal", "Taxable Value", "Taxable Amount", "Taxable Amt"),
        "tax": None,
        "grand_total": amount_after(t, "Grand Total", "Total Amount", "Amount Due", "Total Invoice Value",
                                    "Invoice Total", "Invoice Value", "Amount Payable", "Total Payable", "Net Amount"),
        "payment_terms": kv(t, "Payment Terms"),
    }
    # \b: "GSTIN" is not a tax line (it used to pull in the amount on the line after the GSTIN)
    taxes = [to_float(x) for x in re.findall(r"\b(?:IGST|CGST|SGST|UTGST|GST)\b[^\n]*?\n?[^\n]*?" + MONEY, t, re.I)]
    if not taxes:   # tax lines without a currency sign: "CGST 9%     3,825.00"
        taxes = [to_float(x) for x in re.findall(r"(?im)^\W*(?:IGST|CGST|SGST|UTGST)\b[^\n]*?([\d,]+\.\d{2})\s*$", t)]
    # one unreadable GST line makes the GST unknown: adding up only the readable lines would make the totals
    # look wrong and reject a valid invoice
    f["tax"] = None if (not taxes or any(x is None for x in taxes)) else round(sum(taxes), 2)
    return f, f["invoice_no"]


def extract_contract(t):
    term = to_int(first(r"valid for\s+(\d+)\s+months", t) or first(r"Term\W+(\d+)\s+months", t))
    value, freq = None, "N/A"
    pay = first(r"Payment\.?\s*([^\n]+(?:\n[^\n]+)?)", t) or \
        kv(t, "Contract Value", "Annual Value", "Agreement Value", "Contract Amount", "Fees", "Fee", "Licence Fee",
           "License Fee", "Consideration")
    if re.search(r"no monetary", pay, re.I):
        value = 0.0
    else:
        m = re.search(MONEY + r"(\s*\d)?\s*(per month|per quarter|one-time|per annum)?", pay, re.I)
        if m and well_formed_amount(m.group(1)) and not m.group(2):
            value = to_float(m.group(1))
            freq = (m.group(3) or "one-time").lower()
        # else: OCR broke the number ("4,91 600.00", "2,29,6") - left unread, so the contract is escalated
        # instead of a Rs 59 lakh contract being read as Rs 491
    # None (not 0) when the amount could not be read, so the value rule cannot be passed by an unreadable number
    annual = None if value is None else value * {"per month": 12, "per quarter": 4, "per annum": 1,
                                                 "one-time": 1}.get(freq, 1)
    # every "Signed:" must be followed by a name; OCR often drops the ____ of a blank line
    # "Signed for A: name      Signed for B: name" may share one line
    sigs = [re.sub(r"^[^:;\n]{0,60}?[:;]\s*", "", x, count=1) if re.match(r"\s*(for|by)\b", x, re.I) else x
            for x in re.findall(r"Signed\b\s*[:;]?\s*(.*?)(?=\s{3,}Signed\b|$)", t, re.I | re.M)]
    # a name ends where the next field starts: "Arjun Date: 09/07/2025" -> "Arjun"; a blank line that OCR read
    # as "ste:" (from "Date:") leaves nothing, so it does not count as a signature
    names = [re.sub(r"\s*\S*[:;].*$", "", x).strip() for x in sigs]
    named = [x for x in names if re.match(r"[A-Za-z]", x) and re.search(r"[A-Za-z]{2,}", x)
             and not re.match(r"Date\b", x, re.I)]                       # "R. Venkatesh" counts as a name
    if re.search(r"not signed|unsigned", t, re.I) or any(re.search(r"_{3,}", x) for x in sigs):
        signed = False
    elif len(sigs) >= 2:
        signed = len(named) >= 2
    else:
        signed = None                               # could not find both signature lines
    f = {
        "contract_no": first(r"(CON-\d+)", t),
        "agreement_type": kv(t, "Agreement Type") or first(r"^\s*([A-Z \-]+AGREEMENT)", t, re.M),
        "effective_date": date_kv(t, "Effective Date", "Start Date", "Commencement Date", "Date"),
        "end_date": date_kv(t, "End Date", "Expiry Date", "Valid Till", "Valid Until"),
        "party_a": kv(t, "Party A"),
        "party_b": kv(t, "Party B"),
        "term_months": term,
        "value": value,
        "payment_frequency": freq,
        "annualised_value": annual,
        "notice_days": _notice_days(t),
        "liability": _liability(t),
        "signed_by_both": signed,
        "jurisdiction": kv(t, "Jurisdiction"),
    }
    return f, f["contract_no"]


def _liability(t):
    """The liability sentence, joined with its next line when a PDF wrapped it ("... paid in the\npreceding 12 months")."""
    m = re.search(r"liability of either party is\s+([^\n]+)(?:\n([^\n]*))?", t, re.I)
    if not m:
        return kv(t, "Liability").rstrip(". ")
    text, nxt = m.group(1).strip(), (m.group(2) or "").strip()
    if not text.endswith(".") and nxt and not re.match(r"\d+\.|[A-Z][A-Za-z ]+\s*[:.]", nxt):
        text += " " + nxt
    return text.rstrip(". ")


def _notice_days(t):
    d = first(r"terminate with\s+(\d+)\s+days", t)
    if d:
        return to_int(d)
    clause = kv(t, "Termination", "Termination Clause", "Notice Period")
    m = re.search(r"(\d+)\s*(days?|months?)", clause, re.I)
    if not m:
        return None
    return int(m.group(1)) * (30 if m.group(2).lower().startswith("month") else 1)


EMAIL_CATEGORIES = [
    ("Legal Notice", r"legal notice|breach of contract|legal proceedings|advocate"),
    ("Customer Complaint", r"complain|defective|consumer forum|not resolved"),
    ("Approval Request", r"approval required|requesting your approval|approve"),
    ("Invoice Query", r"unpaid|payment status|invoice\s+ref|accounts team"),
    ("Purchase Request", r"purchase (order|request)|quotation|raise a po"),
    ("IT Support Request", r"vpn|outlook|printer|shared drive|it team|asset tag|helpdesk|password|laptop|"
                           r"not booting|cannot log ?in|wi-?fi"),
    ("Leave Notification", r"on leave|leave intimation|will be on leave"),
    ("Meeting Request", r"meeting|slot works|let'?s meet"),
    ("Project Update", r"update|milestone|% of the planned"),
]


def _email_body(t):
    m = re.search(r"Message-ID\W*\n?\s*\S+", t, re.I)
    return t[m.end():] if m else t


def extract_email(t):
    cat = "General"
    focus = kv(t, "Subject") + "\n" + _email_body(t)
    for name, pat in EMAIL_CATEGORIES:
        if re.search(pat, focus, re.I):
            cat = name
            break
    f = {
        "from": kv(t, "From"),
        "to": kv(t, "To"),
        "subject": kv(t, "Subject"),
        "date": kv(t, "Date"),
        "priority": kv(t, "Priority") or "Normal",
        "attachments": kv(t, "Attachments") or "None",
        "message_id": first(r"(EML-\d+)", t),
        "email_category": cat,
        "amount": money_after(_email_body(t), "cost", "budget", "for", "dues of"),
    }
    return f, f["message_id"] or f["subject"][:40]


LEAVE_TYPES = ["Casual Leave", "Sick Leave", "Earned Leave", "Maternity Leave", "Paternity Leave", "Loss of Pay",
               "Compensatory Off", "Bereavement Leave"]


def extract_leave(t):
    lt = first(r"(Casual Leave|Sick Leave|Earned Leave|Maternity Leave|Paternity Leave|Loss of Pay|"
               r"Compensatory Off|Bereavement Leave)", t)
    # the rules compare exact names, so "sick leave" in a letter must become "Sick Leave"
    lt = next((x for x in LEAVE_TYPES if x.lower() == re.sub(r"\s+", " ", lt).lower()), lt)
    # balance table row: "<Leave type>  entitled  availed  balance" (OCR may garble the last cell)
    bal, bal_options = None, set()
    # the section title may carry OCR specks ("BALANCE ; ."), and a scan may lose the DECLARATION heading after it
    head = re.search(r"BALANCE[ \t;:.,|_\-\u2014]*\n", t, re.I)
    block = re.split(r"DECLARAT|hereby", t[head.end():head.end() + 250], maxsplit=1, flags=re.I)[0] if head else None
    if block is not None:
        # cells may be on one line (OCR, Word) or one per line (PDF text); OCR may read a lone 1 as i or l
        row = re.search(r"(?:Leave|Loss of Pay|Off)\b([\s\S]{0,40})", block.split("Balance", 1)[-1], re.I)
        cells = re.sub(r"(?<!\w)[il](?!\w)", " 1 ", row.group(1)) if row else ""   # not "|": table borders
        # ... and a 0 as "()", "t)", "(0" or a lone "o" (the sum check below still has to hold)
        cells = re.sub(r"\(\)|(?<!\w)t\)|\([0oO](?!\d)|(?<!\w)[oO](?!\w)", " 0 ", cells)
        nums = [int(x) for x in re.findall(r"\b\d{1,3}\b", cells)][:6]
        # entitled - availed = balance must hold; OCR noise ("7 8 : 5 . 3") may add a number in front. A row that
        # does not add up is left unread (the document is escalated) instead of guessing a balance, because a
        # balance read too high would approve leave the employee does not have.
        for i in range(len(nums) - 2):
            if nums[i] - nums[i + 1] == nums[i + 2]:
                bal = nums[i + 2]
                break
        if bal is None and len(nums) == 3:
            e, a, b = nums
            if len(str(a + b)) > len(str(e)) and str(a + b).endswith(str(e)):
                bal = b                          # entitled lost its first digit ("1 5 6" for 11 5 6): balance is as read
            elif e - a >= 0 and len(str(e - a)) > len(str(b)) and str(e - a).endswith(str(b)):
                bal_options = {e - a, b}         # balance lost a digit ("11 0 1"): decide only if both agree
        if bal is None and len(nums) == 2:
            # a cell was lost: "8 5" is either entitled+availed (balance 3) or ?+balance (balance 5)
            bal_options = {x for x in (nums[0] - nums[1], nums[1]) if x >= 0}
    if bal is None:     # "Leave Balance: Casual Leave 5" / "Available Balance: 8 days" / "my balance is 6 days"
        lab = kv(t, "Leave Balance", "Available Balance", "Balance Leave", "Leave Available", "Balance Available")
        bal = last_int(lab) if lab and not re.search(r"entitled|availed", lab, re.I) else None
    if bal is None:
        m = (re.search(r"balance\s+(?:is|of)\s+(\d{1,3})\b", t, re.I)
             or re.search(r"\b(\d{1,3})\s+(?:[a-z]+\s+){0,2}(?:leaves?|days?)\s+(?:remaining|left|available|in balance)", t, re.I))
        bal = int(m.group(1)) if m else None
    cert = kv(t, "Medical Certificate Attached", "Medical Certificate")
    cert_norm = "Yes" if re.search(r"\byes\b", cert, re.I) else ("No" if re.search(r"\bno\b", cert, re.I) else "N/A")
    f = {
        "application_no": first(r"(LV-\d+)", t),
        "employee_name": kv(t, "Employee Name", "Name of Employee", "Name of the Employee", "Employee"),
        "employee_id": first(r"(EMP\d+)", t),
        "department": kv(t, "Department"),
        "leave_type": lt,
        "from_date": date_kv(t, "From Date", "Leave From", "Period From", "From"),
        "to_date": date_kv(t, "To Date", "Leave To", "Period To", "Till", "To"),
        "num_days": to_int(kv(t, "Number of Days", "No. of days", "No of days", "No. of leave days", "Total Days",
                              "Days Requested", "Days")),
        "leave_balance": bal,
        "applied_on": date_kv(t, "Date of Application", "Applied on", "Application Date", "Date"),
        "medical_certificate": cert_norm,
        "reason": kv(t, "Reason"),
    }
    if not f["from_date"]:       # "Leave Period: 06/03/2025 to 07/03/2025" or prose "from 10/03/2025 to 11/03/2025"
        m = re.search(r"(?:from\s+|period\W+)" + DATE + r"\s*(?:to|till|until|-)\s*" + DATE, t, re.I)
        if m:
            f["from_date"], f["to_date"] = m.group(1), m.group(2)
    if f["num_days"] is None:   # "grant me Casual Leave for 2 days", "1 day sick leave"
        m = (re.search(r"\bfor\s+(\d{1,3})\s*(?:\(\w+\)\s*)?days?\b", t, re.I)
             or re.search(r"\b(\d{1,3})\s*days?\s+(?:of\s+)?(?:casual|sick|earned|leave)", t, re.I))
        f["num_days"] = int(m.group(1)) if m else None
    # recompute days from dates when OCR lost the number
    a, b = parse_date(f["from_date"]), parse_date(f["to_date"])
    if a and b and (f["num_days"] is None or f["num_days"] > 400):
        f["num_days"] = (b - a).days + 1
    if f["leave_balance"] is None and bal_options and f["num_days"] is not None:
        # use the lost-cell row only when every reading gives the same decision; otherwise leave it unread
        lo, hi = min(bal_options), max(bal_options)
        if f["num_days"] <= lo:
            f["leave_balance"] = lo          # enough leave under every reading
        elif f["num_days"] > hi:
            f["leave_balance"] = hi          # not enough under any reading
    return f, f["application_no"]


REPORT_TYPES = ["Monthly Sales Report", "Financial Summary Report", "Project Status Report", "Incident Report",
                "Internal Audit Report", "Inventory Report", "HR Monthly Report"]


# a blank sign-off line that OCR ran into the next field ("Date of Submission: ...") is still blank
NOT_A_NAME = r"(date|submission|submitted|signature|period|department|prepared|remarks|comments|page)\b"
BLANK_SIGNOFF = r"^(pending|awaited|not (yet )?(signed|reviewed)|to be (signed|reviewed)|n/?a|nil|none|-+|_+)?\W*$"


def _reviewer(t):
    """Name on the sign-off line; "" when the line exists but is blank / pending; None when there is no such line.
    An explicit sign-off line wins over a "Reviewed by" name."""
    for labels in (("Reviewer sign-off", "Reviewer signoff", "Reviewer signature", "Sign-off", "Signed off by",
                    "Approved by"), ("Reviewed By", "Checked by", "Verified by")):
        present = any(re.search(r"(?im)(?:^\W*|\s{3,})" + re.escape(l).replace(r"\ ", r"\s+") + r"\s*[:|;]", t)
                      for l in labels)
        if present:
            v = kv(t, *labels, blank_if_label=True)
            if re.match(BLANK_SIGNOFF, v.strip(), re.I) or re.match(NOT_A_NAME, v.strip(), re.I):
                return ""
            return v
    if not has_label(t, "Reviewed By"):
        return None
    v = kv(t, "Reviewed By", blank_if_label=True)
    return "" if re.match(NOT_A_NAME, v.strip(), re.I) else v


def extract_report(t):
    rtype = first(r"(Monthly Sales Report|Financial Summary Report|Project Status Report|Incident Report|"
                  r"Internal Audit Report|Inventory Report|HR Monthly Report)", t)
    rtype = next((r for r in REPORT_TYPES if r.lower() == rtype.lower()), rtype)
    variance = None
    m = re.search(r"Total[^\n]*?([+-]\d+(?:\.\d+)?)%", t) or re.search(r"Schedule variance:\s*([+-]?\d+(?:\.\d+)?)%", t) \
        or re.search(r"(?i)variance\s*[:|]?\s*([+-]?\d+(?:\.\d+)?)\s*%", t)
    if m:
        variance = float(m.group(1))
    elif re.search(r"(\d+(?:\.\d+)?)% (above|below) target", t):
        mm = re.search(r"(\d+(?:\.\d+)?)% (above|below) target", t)
        variance = float(mm.group(1)) * (1 if mm.group(2) == "above" else -1)
    attr = first(r"Attrition[^\d%]{0,40}?(\d+(?:\.\d+)?)\s*%", t)
    reviewer = _reviewer(t)
    f = {
        "report_no": first(r"(RPT-\d+)", t),
        "report_type": rtype,
        "period": kv(t, "Period"),
        "department": kv(t, "Department"),
        "prepared_by": kv(t, "Prepared By"),
        "reviewed_by": reviewer,
        "variance_pct": variance,
        "severity": first(r"Severity\W+(Low|Medium|High|Critical)", t) or first(r"(low|medium|high|critical) severity", t).title(),
        "audit_issues": max(len(re.findall(r"Needs Improvement|Non-compliant", t, re.I)),
                            to_int(kv(t, "Audit findings", "Audit observations", "Findings", "No. of observations")) or 0),
        "items_to_reorder": max(len(re.findall(r"\bReorder\b(?!\s*Level)", t)),
                                to_int(kv(t, "Items below reorder level", "Items to reorder", "Items below reorder")) or 0),
        "attrition_pct": float(attr) if attr else None,
    }
    return f, f["report_no"]


EXTRACTORS = {"invoice": extract_invoice, "contract": extract_contract, "email": extract_email,
              "leave": extract_leave, "report": extract_report}

KEY_FIELDS = {
    "invoice": ["invoice_no", "invoice_date", "vendor", "subtotal", "grand_total"],
    "contract": ["contract_no", "party_b", "effective_date", "term_months"],
    "email": ["from", "subject"],
    "leave": ["employee_name", "leave_type", "from_date", "num_days"],
    "report": ["report_no", "report_type", "prepared_by"],
}


def extract_entities(text):
    nlp = get_nlp()
    if nlp is None:
        return {}
    doc = nlp(text[:5000])
    ents = {}
    for e in doc.ents:
        if e.label_ in ("ORG", "PERSON", "MONEY", "DATE", "GPE"):
            ents.setdefault(e.label_, [])
            if e.text not in ents[e.label_] and len(ents[e.label_]) < 6:
                ents[e.label_].append(e.text)
    return ents


def extract_fields(doc_type, text):
    """Return (fields, reference, completeness 0..1)."""
    fn = EXTRACTORS.get(doc_type)
    if fn is None:
        return {}, "", 0.0
    fields, ref = fn(text)
    keys = KEY_FIELDS[doc_type]
    found = sum(1 for k in keys if fields.get(k) not in (None, "", [])) / len(keys)
    return fields, ref, round(found, 2)
