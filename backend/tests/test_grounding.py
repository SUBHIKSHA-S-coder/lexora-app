"""
Every figure in a model reply must come from the documents and policy the model was given (no database needed).
The chatbot-level behaviour (a reply with a wrong figure is replaced by the rule-based answer) is tested in
test_assistant.py.
"""
import pytest

from app.services.assistant.grounding import unsupported

CONTEXT = """Company policy: invoices are approved automatically up to Rs. 5,00,000; leave up to 10 days.
Totals: 12 documents; APPROVED: 7, ESCALATED: 4, REJECTED: 1.
--- Document 1 ---
Reference: INV-2024-10212
Status: ESCALATED
Submitted by: Jaya on 05 Mar 2025
Risk score: 46/100
Reasons: Total Rs. 9,13,367 is above the auto-approval limit of Rs. 5,00,000; Medium confidence (49%)
Key fields: invoice date: 03/03/2025; due date: 02/04/2025; grand total: 913367.0"""


@pytest.mark.parametrize("reply", [
    "[INV-2024-10212] is waiting for a reviewer: its total of Rs. 9,13,367 is above the Rs. 5,00,000 limit.",
    "Risk score 46/100, and the classifier was 49% sure of the type.",
    "Invoice dated 3 March 2025, due on 02/04/2025, submitted on 05/03/2025.",    # same dates, other formats
    "The total is about Rs. 9.13 lakh, above the 5 lakh limit.",                  # rounded, within 0.5%
    "1. [INV-2024-10212] - escalated\n2. 4 documents are waiting",                # list numbers are not facts
    "Ungal invoice [INV-2024-10212] reviewer-kitta pending-la irukku.",           # no figures at all
    "INV-2024-10212 was uploaded in 2025.",
])
def test_grounded_replies_pass(reply):
    assert unsupported(reply, CONTEXT, "why is my invoice waiting?") == []


@pytest.mark.parametrize("reply, bad", [
    ("[INV-2024-10212] has a total of Rs. 9,31,367.", "9,31,367"),            # transposed digits
    ("It is due on 12/04/2025.", "12/04/2025"),                              # moved date
    ("See [INV-2024-99999] for details.", "[INV-2024-99999]"),               # invented reference
    ("You have 5 documents waiting for approval.", "5"),                      # invented count
    ("The total is about Rs. 9.5 lakh.", "9.5 lakh"),                         # wrong rounding
    ("Leave up to 15 days is approved automatically.", "15"),                 # wrong policy figure
])
def test_unsupported_figures_are_caught(reply, bad):
    assert bad in unsupported(reply, CONTEXT, "")


def test_figures_from_the_question_count():
    assert unsupported("Yes, 3 days of casual leave is within the 10-day limit.", CONTEXT, "can I take 3 days leave?") == []


def test_previous_answers_are_not_evidence():
    # only the CONTEXT and the current question are trusted, so a wrong figure cannot be repeated from history
    assert unsupported("As I said, the total is Rs. 7,77,777.", CONTEXT, "and the total?") == ["7,77,777"]
