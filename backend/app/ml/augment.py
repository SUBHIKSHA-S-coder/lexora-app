"""
app/ml/augment.py
Training-data augmentation: noisier copies of the template documents.

The 2,000 training documents come from templates, so the classifier can learn the template layout instead
of the content (it was only 49% sure of a plainly worded GST invoice). Each copy keeps its label but changes
what real paperwork changes: other label wording, missing lines, a moved block, typos, all-caps/lower-case.
Used only on the training split; the test split stays untouched.
"""
import random
import re

# other wording for the same field, as seen on real paperwork
SYNONYMS = {
    "Invoice No": ["Invoice #", "Inv. No.", "Bill No", "Invoice Number"],
    "Invoice Date": ["Dated", "Inv. Date", "Bill Date"],
    "Grand Total": ["Total Invoice Value", "Amount Payable", "Invoice Total", "Net Amount", "Total"],
    "Sub Total": ["Taxable Value", "Taxable Amount", "Subtotal"],
    "Seller": ["Supplier", "Vendor", "From"],
    "PO Number": ["Buyer's Order No.", "P.O. No", "Customer PO"],
    "Due Date": ["Payment due", "Due on"],
    "Employee Name": ["Name of Employee", "Name"],
    "Number of Days": ["No. of days", "Total days"],
    "Leave Balance": ["Available Balance", "Balance leave"],
    "Date of Application": ["Applied on", "Date"],
    "Reviewed By": ["Checked by", "Approved by"],
    "Prepared By": ["Prepared by", "Compiled by"],
    "Effective Date": ["Start Date", "Commencement Date"],
    "End Date": ["Expiry Date"],
    "Subject": ["Sub", "Re"],
}
DROP_LINE = 0.35     # share of lines removed (missing sections, partial scans)
TYPO_RATE = 0.04     # share of words with a typo


def _typo(word: str, rng: random.Random) -> str:
    if len(word) < 4:
        return word
    i, k = rng.randrange(len(word) - 1), rng.random()
    if k < 0.4:
        return word[:i] + word[i + 1] + word[i] + word[i + 2:]      # swapped letters
    if k < 0.7:
        return word[:i] + word[i + 1:]                              # missing letter
    return word[:i] + word[i] + word[i:]                            # doubled letter


def augment(text: str, rng: random.Random) -> str:
    """A noisier copy of one training document; its document type does not change."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    keep = [ln for ln in lines if rng.random() > DROP_LINE] or lines[:5]
    if len(keep) > 6 and rng.random() < 0.5:                        # move a block of three lines elsewhere
        i = rng.randrange(len(keep) - 3)
        block = keep[i:i + 3]
        del keep[i:i + 3]
        keep.insert(rng.randrange(len(keep)), "\n".join(block))
    out = "\n".join(keep)
    for label, alternatives in SYNONYMS.items():
        if label.lower() in out.lower() and rng.random() < 0.6:
            out = re.sub(re.escape(label), rng.choice(alternatives), out, flags=re.I)
    out = " ".join(_typo(w, rng) if rng.random() < TYPO_RATE else w for w in out.split(" "))
    r = rng.random()
    return out.upper() if r < 0.1 else out.lower() if r < 0.2 else out
