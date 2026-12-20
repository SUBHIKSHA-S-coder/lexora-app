"""
app/services/assistant/grounding.py
Checks that every number, date and document reference in a model reply comes from what the model was given.

A small local model can copy "Rs. 9,13,367" as "Rs. 9,31,367", move a date, or invent a reference. The words
around a wrong figure read fine, so a user would believe it. Before a reply is shown, each figure in it is looked
up in the CONTEXT and the user's question:

  - document references in square brackets, e.g. [INV-2025-10012]   must appear in the context
  - dates (10/03/2025, 10.03.2025, 10 Mar 2025, March 10, 2025)        must be a date in the context
  - amounts and other numbers (9,13,367 / 9,13,367.00 / 9.13 lakh / 49%) must be a number in the context

Anything else is "unsupported" and the caller discards the reply (the rule-based engine answers instead).
List markers ("1.", "2)") are not facts and are ignored. Numbers written in words are not checked.
"""
import re
from datetime import date, datetime

MONTHS = "Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec"
_MON = rf"(?:{MONTHS})[a-z]*\.?"
DATE_PATTERNS = [
    re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}|\d{2})\b"),                     # 10/03/2025
    re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?[ -]({_MON})[ -,]*(\d{{4}})\b", re.I),     # 10 Mar 2025
    re.compile(rf"\b({_MON})[ -](\d{{1,2}})(?:st|nd|rd|th)?,?[ -](\d{{4}})\b", re.I),     # March 10, 2025
    re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"),                                         # 2025-03-10
]
CITATION = re.compile(r"\[([^\[\]\n]{2,40})\]")
LIST_MARKER = re.compile(r"(?m)^\s*\d{1,2}[.)]\s+")
NUMBER = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?)(\s*(?:lakhs?|lacs?|crores?|cr\b|k\b|%))?",
                    re.I)
SCALE = {"lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "crore": 1e7, "crores": 1e7, "cr": 1e7, "k": 1e3}


def _month(s: str) -> int:
    return datetime.strptime(s[:3].title(), "%b").month


def _dates(text: str) -> tuple[set[date], str]:
    """Dates found in the text, and the text with them blanked out (so their digits are not read as numbers)."""
    found: set[date] = set()

    def keep(m: re.Match, pat_index: int) -> str:
        g = m.groups()
        try:
            if pat_index == 0:
                y = int(g[2]) + (2000 if len(g[2]) == 2 else 0)
                found.add(date(y, int(g[1]), int(g[0])))
            elif pat_index == 1:
                found.add(date(int(g[2]), _month(g[1]), int(g[0])))
            elif pat_index == 2:
                found.add(date(int(g[2]), _month(g[0]), int(g[1])))
            else:
                found.add(date(int(g[0]), int(g[1]), int(g[2])))
        except ValueError:
            return m.group(0)               # not a real date (e.g. 46/100): leave it for the number check
        return " "

    for i, pat in enumerate(DATE_PATTERNS):
        text = pat.sub(lambda m, i=i: keep(m, i), text)
    return found, text


def _numbers(text: str) -> list[tuple[str, float, float]]:
    """(as written, value, tolerance) for every number. Rounded forms (9.13 lakh) get a 0.5% tolerance."""
    out = []
    for m in NUMBER.finditer(text):
        value = float(m.group(1).replace(",", ""))
        unit = (m.group(2) or "").strip().lower()
        if unit in SCALE:
            out.append((m.group(0).strip(), value * SCALE[unit], value * SCALE[unit] * 0.005))
        else:
            out.append((m.group(0).strip(), value, 0.005))
    return out


def _known(context: str) -> tuple[set[str], set[date], list[float]]:
    refs = {r.upper() for r in re.findall(r"[A-Z]{2,4}[-/][\w/-]+|[\w.-]+\.(?:pdf|docx|png|jpe?g)", context, re.I)}
    dates, rest = _dates(context)
    nums = [v for _, v, _ in _numbers(rest)]
    # a date's year may be mentioned on its own ("in 2025"); its day and month may not, or "5 documents" would
    # pass because some date says "05 Mar". Fractions such as 0.49 may be shown as 49%.
    nums += [d.year for d in dates]
    nums += [round(v * 100, 2) for v in nums if 0 < v < 1]
    return refs, dates, nums


def unsupported(reply: str, context: str, question: str = "") -> list[str]:
    """Figures in the reply that are not in the context or the question. Empty list = grounded."""
    source = f"{context}\n{question}"
    refs, known_dates, known_nums = _known(source)
    problems = []

    text = reply
    for m in CITATION.finditer(reply):
        cite = m.group(1).strip()
        if cite.upper() not in refs and cite.upper() not in source.upper():
            problems.append(f"[{cite}]")
        text = text.replace(m.group(0), " ")
    for ref in refs:                                  # references written without brackets are not numbers
        text = re.sub(re.escape(ref), " ", text, flags=re.I)

    text = LIST_MARKER.sub(" ", text)
    reply_dates, text = _dates(text)
    problems += [d.strftime("%d/%m/%Y") for d in sorted(reply_dates - known_dates)]
    for written, value, tol in _numbers(text):
        if not any(abs(value - k) <= max(tol, 0.005) for k in known_nums):
            problems.append(written)
    return problems
