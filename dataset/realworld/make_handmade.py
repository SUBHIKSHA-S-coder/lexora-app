"""
dataset/realworld/make_handmade.py
Builds the hand-made "messy" test set: 40 documents written to look like real paperwork rather than
the 2,000 template documents the classifier was trained on.

What is different from the training templates:
  - other layouts and label wording ("GSTIN/UIN", "Buyer's Order No.", "Amount Payable", letter-style leave)
  - typos, missing fields, Indian-English and Tanglish phrasing, forwarded e-mail chains
  - phone-photo style images (perspective, shadow, JPEG artefacts) and crooked low-quality scans

Each document's expected decision is what Lexora's default policy should produce if a careful clerk
read it (README "How a document flows"). These are still documents written by us, not real-world data,
and the results are reported separately from any real documents you add.

    python dataset/realworld/make_handmade.py        # writes dataset/realworld/handmade/ + labels.csv
Needs: python-docx, reportlab, Pillow, numpy.
"""
from __future__ import annotations

import csv
import random
import textwrap
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
OUT = HERE / "handmade"
FONTS = {
    "sans": "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "serif": "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
    "mono": "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "poppins": "/usr/share/fonts/truetype/google-fonts/Poppins-Regular.ttf",
}

# (file stem, format, doc_type, expected decision, why, style, text)
DOCS = [
    # ── invoices ────────────────────────────────────────────────────────────────────────────────
    ("inv_gt_traders", "docx", "invoice", "APPROVE", "valid GST invoice, different label wording", "sans", """
GT TRADERS & SUPPLIERS
No. 14, Mettupalayam Road, Coimbatore 641043   Ph: 0422-2451198
GSTIN/UIN: 33AAFCG2231K1ZB
TAX INVOICE
Invoice #: GT/2025-26/0147            Dated: 03-Mar-2025
Buyer's Order No.: PO-88213           Payment due: 02-Apr-2025
Buyer: Sri Lakshmi Engineering Works, Avinashi Road, Coimbatore
Sl  Description of Goods            HSN    Qty   Rate      Amount
1   MS Angle 50x50x5                7216   50    450.00    22,500.00
2   GI Sheet 18G                    7210   20    1,000.00  20,000.00
Taxable Value                                              42,500.00
CGST 9%                                                    3,825.00
SGST 9%                                                    3,825.00
Total Invoice Value                                        50,150.00
Amount in words: Fifty Thousand One Hundred Fifty Only
for GT TRADERS & SUPPLIERS   Authorised Signatory"""),
    ("inv_cash_bill_photo", "jpg", "invoice", "ESCALATE", "no GSTIN and no PO on a shop bill", "mono", """
SRI MURUGAN HARDWARES
Gandhi Bazaar, Salem
CASH BILL                     Bill No: 2231
Date: 14/02/2025
Item                 Qty   Rate    Amt
PVC pipe 1 inch       10   120   1200
Elbow joint           20    18    360
Solvent cement         2   390    780
                        Total : 2340
Thank you. Visit again."""),
    ("inv_total_mismatch", "pdf", "invoice", "REJECT", "grand total does not equal subtotal + GST", "sans", """
TAX INVOICE
Invoice No: INV-2025-55102
Invoice Date: 11/01/2025
Due Date: 10/02/2025
PO Number: PO-77140
Seller: Bluepeak Electricals Pvt Ltd
Seller GSTIN: 33AABCB9921M1Z3
Bill To: TechCorp India Pvt Ltd
Description: Copper cable 4 sq mm (25 coils)
Sub Total  Rs. 1,20,000.00
CGST @ 9%  Rs. 10,800.00
SGST @ 9%  Rs. 10,800.00
Grand Total  Rs. 1,51,600.00
Authorised Signatory"""),
    ("inv_high_value_photo", "jpg", "invoice", "ESCALATE", "total above the Rs 5,00,000 auto-approval limit", "sans", """
TAX INVOICE
Invoice No: INV-2025-60311
Invoice Date: 18/02/2025
Due Date: 20/03/2025
PO Number: PO-90512
Seller: Infinite Computers & Peripherals
Seller GSTIN: 29AAGCI7712Q1ZK
Item: Dell Latitude 5440 laptops x 10
Sub Total  Rs. 6,31,355.93
IGST @ 18%  Rs. 1,13,644.07
Grand Total  Rs. 7,45,000.00
Bank: HDFC Bank, Indiranagar"""),
    ("inv_due_before_date", "docx", "invoice", "REJECT", "due date is before the invoice date", "serif", """
INVOICE
Invoice No: INV-2025-58820
Invoice Date: 25/02/2025
Due Date: 15/02/2025
PO Number: PO-60217
Seller: Kaveri Office Solutions
Seller GSTIN: 33AAKFK4410P1Z9
Bill To: TechCorp India Pvt Ltd
Printer toner HP 88A x 12
Sub Total  Rs. 36,000.00
CGST @ 9%  Rs. 3,240.00
SGST @ 9%  Rs. 3,240.00
Grand Total  Rs. 42,480.00"""),
    ("inv_amount_payable", "pdf", "invoice", "APPROVE", "valid invoice, 'Amount Payable' wording", "serif", """
NORTHWIND STATIONERY CO.
Tax Invoice
Invoice No: INV-2025-50419
Invoice Date: 04/03/2025
Due Date: 03/04/2025
PO Number: PO-55210
Seller GSTIN: 33AACCN5521H1ZQ
Bill To: TechCorp India Pvt Ltd, Chennai
A4 paper reams (75 GSM) x 100, Box files x 40
Sub Total  Rs. 31,000.00
CGST @ 9%  Rs. 2,790.00
SGST @ 9%  Rs. 2,790.00
Amount Payable  Rs. 36,580.00
E&OE. Subject to Chennai jurisdiction."""),
    ("inv_igst_scan", "png", "invoice", "APPROVE", "valid IGST invoice, crooked scan", "sans", """
TAX INVOICE
Invoice No: INV-2025-51870
Invoice Date: 07/03/2025
Due Date: 06/04/2025
PO Number: PO-61902
Seller: Vertex Networks LLP
Seller GSTIN: 27AAKFV3390B1Z1
Bill To: TechCorp India Pvt Ltd
Cisco 24-port switch x 2
Sub Total  Rs. 84,000.00
IGST @ 18%  Rs. 15,120.00
Grand Total  Rs. 99,120.00
Authorised Signatory"""),
    ("inv_no_po", "docx", "invoice", "ESCALATE", "purchase order number missing", "sans", """
TAX INVOICE
Invoice No: INV-2025-53311
Invoice Date: 21/02/2025
Due Date: 23/03/2025
PO Number: -
Seller: Coastal Caterers
Seller GSTIN: 33AAJFC8812D1Z6
Bill To: TechCorp India Pvt Ltd
Lunch for training programme, 60 persons x 2 days
Sub Total  Rs. 48,000.00
CGST @ 2.5%  Rs. 1,200.00
SGST @ 2.5%  Rs. 1,200.00
Grand Total  Rs. 50,400.00"""),
    ("inv_crumpled_photo", "jpg", "invoice", "APPROVE", "valid invoice photographed at an angle", "serif", """
TAX INVOICE
Invoice No: INV-2025-50977
Invoice Date: 12/03/2025
Due Date: 11/04/2025
PO Number: PO-63380
Seller: Prime Packaging Industries
Seller GSTIN: 33AAHFP2290K1ZE
Bill To: TechCorp India Pvt Ltd
Corrugated boxes 5-ply x 2000
Sub Total  Rs. 72,000.00
CGST @ 6%  Rs. 4,320.00
SGST @ 6%  Rs. 4,320.00
Grand Total  Rs. 80,640.00"""),
    ("inv_typos", "pdf", "invoice", "APPROVE", "valid invoice with spelling mistakes", "mono", """
TAX INVOCE
Invoce No: INV-2025-52640
Invoice Dt: 28/02/2025
Due Date: 30/03/2025
PO Number: PO-58824
Seller: Raja Electrical Contractors
Seller GSTIN: 33AAPFR6619L1Z2
Bill To: Techcorp india pvt ltd
Rewiring work - 2nd floor (labour + material)
Sub Total  Rs. 64,000.00
CGST @ 9%  Rs. 5,760.00
SGST @ 9%  Rs. 5,760.00
Grand Totl  Rs. 75,520.00"""),
    # ── contracts ───────────────────────────────────────────────────────────────────────────────
    ("con_services_ok", "pdf", "contract", "APPROVE", "standard terms within policy, signed by both", "serif", """
SERVICE AGREEMENT
Agreement No: CON-5101
This Service Agreement is made on 01/03/2025 between TechCorp India Pvt Ltd ("Client") and
Sunrise Facility Services Pvt Ltd ("Service Provider").
Effective Date: 01/04/2025
End Date: 31/03/2027
Term: 24 months
Contract Value: Rs. 18,00,000 per year
Scope: housekeeping and pantry services at the Chennai office.
Liability: limited to the fees paid in the preceding 12 months.
Termination: either party may terminate with 60 days written notice.
Governing law: India; courts at Chennai.
Signed for the Client: R. Venkatesh, Director        Date: 01/03/2025
Signed for the Service Provider: Meera Nair, CEO     Date: 01/03/2025"""),
    ("con_nda_unsigned", "docx", "contract", "REJECT", "second party has not signed", "serif", """
NON-DISCLOSURE AGREEMENT
Agreement No: CON-5102
Between TechCorp India Pvt Ltd and Quantix Analytics LLP.
Effective Date: 15/03/2025
End Date: 14/03/2027
Term: 24 months
Contract Value: Rs. 0 per year
Purpose: evaluation of a data analytics partnership.
Liability: limited to direct damages.
Termination: 30 days written notice by either party.
Signed for TechCorp India Pvt Ltd: Anand Raghavan, CFO   Date: 15/03/2025
Signed for Quantix Analytics LLP: ____________________   Date: ________"""),
    ("con_lease_scan", "png", "contract", "ESCALATE", "term of 60 months is above the 36-month limit", "serif", """
LEASE AGREEMENT
Agreement No: CON-5103
Lessor: Green Park Properties   Lessee: TechCorp India Pvt Ltd
Premises: 4,200 sq ft, 3rd floor, Olympia Tech Park, Guindy
Effective Date: 01/05/2025
End Date: 30/04/2030
Term: 60 months
Contract Value: Rs. 21,60,000 per year
Liability: limited to the security deposit.
Termination: 6 months notice after lock-in of 24 months.
Signed for the Lessor: K. Balaji       Signed for the Lessee: R. Venkatesh"""),
    ("con_consulting_high", "docx", "contract", "ESCALATE", "value above Rs 25,00,000 per year", "sans", """
CONSULTING AGREEMENT
Agreement No: CON-5104
TechCorp India Pvt Ltd engages Arvind & Co. Management Consultants.
Effective Date: 01/04/2025
End Date: 31/03/2026
Term: 12 months
Contract Value: Rs. 40,00,000 per year
Deliverables: ERP selection and implementation oversight.
Liability: limited to 100% of the contract value.
Termination: 45 days written notice.
Signed for TechCorp: R. Venkatesh     Signed for the Consultant: Arvind Kumar"""),
    ("con_unlimited", "pdf", "contract", "ESCALATE", "unlimited liability clause", "serif", """
SOFTWARE LICENSE AGREEMENT
Agreement No: CON-5105
Licensor: CloudLedger Software Pvt Ltd   Licensee: TechCorp India Pvt Ltd
Effective Date: 01/04/2025
End Date: 31/03/2026
Term: 12 months
Contract Value: Rs. 9,60,000 per year
Liability: The Licensee's liability under this agreement shall be unlimited.
Termination: 30 days notice.
Signed for the Licensor: Deepa Menon    Signed for the Licensee: Anand Raghavan"""),
    ("con_dates_wrong_photo", "jpg", "contract", "REJECT", "end date is before the start date", "sans", """
MAINTENANCE AGREEMENT
Agreement No: CON-5106
Between TechCorp India Pvt Ltd and CoolAir HVAC Services.
Effective Date: 01/06/2025
End Date: 31/05/2025
Term: 12 months
Contract Value: Rs. 3,60,000 per year
Scope: quarterly servicing of 14 split AC units.
Liability: limited to the annual fee.
Termination: 30 days written notice.
Signed for TechCorp: S. Priya     Signed for CoolAir: Mohammed Irfan"""),
    ("con_no_termination", "docx", "contract", "ESCALATE", "no termination clause", "serif", """
VENDOR AGREEMENT
Agreement No: CON-5107
TechCorp India Pvt Ltd and Bharat Logistics Pvt Ltd agree as follows.
Effective Date: 01/04/2025
End Date: 31/03/2027
Term: 24 months
Contract Value: Rs. 12,00,000 per year
Services: inbound freight from Chennai port to the Sriperumbudur warehouse.
Liability: limited to the value of goods in transit.
Payment: within 30 days of invoice.
Signed for TechCorp: R. Venkatesh     Signed for Bharat Logistics: P. Senthil"""),
    # ── e-mails ─────────────────────────────────────────────────────────────────────────────────
    ("eml_legal_fwd", "docx", "email", "ESCALATE", "legal notice", "sans", """
---------- Forwarded message ---------
From: Reception <reception@techcorp.in>
Date: Mon, 10 Mar 2025 at 11:02
Subject: Fwd: LEGAL NOTICE - non-payment of dues
To: Legal Team <legal@techcorp.in>

Pls see below, received by courier and email.

From: S. Ramanathan, Advocate <ramanathan.adv@gmail.com>
Subject: LEGAL NOTICE - non-payment of dues
Under instructions from my client Bluepeak Electricals Pvt Ltd, this legal notice is issued to you for
non-payment of Rs. 4,82,000 against invoices dated November 2024. You are called upon to pay the said
amount within 15 days, failing which my client will initiate legal proceedings at your risk and cost."""),
    ("eml_complaint", "pdf", "email", "ESCALATE", "customer complaint", "sans", """
From: Karthik Subramanian <karthik.s@yahoo.co.in>
To: support@techcorp.in
Subject: Very disappointed - order #44812 still not delivered
Date: 06 Mar 2025

Hello,
This is my THIRD email. I placed order #44812 on 12 Feb and paid in full. Nobody has called me back and
the tracking page shows nothing. I want a refund or delivery by this week, otherwise I will raise a
complaint with the consumer forum. Very poor service.
Karthik"""),
    ("eml_approval_screenshot", "png", "email", "ESCALATE", "approval request", "poppins", """
From: Divya Raman <divya.r@techcorp.in>
To: Anand Raghavan <anand.r@techcorp.in>
Subject: Approval needed: Q2 marketing budget
Date: 04 Mar 2025

Hi Anand,
Requesting your approval for the Q2 digital marketing budget of Rs. 6,50,000 (breakup attached).
We need sign-off by Friday to book the campaign slots.
Please approve or let me know if you need changes.
Thanks, Divya"""),
    ("eml_it_password", "docx", "email", "ROUTE", "IT support request", "sans", """
From: Ganesh M <ganesh.m@techcorp.in>
To: IT Helpdesk <it.helpdesk@techcorp.in>
Subject: Laptop not connecting to VPN + password reset
Date: 05 Mar 2025

Hi team,
my VPN is not connecting from home since morning, error 809. Also my email password has expired and
the reset link is not working. Can someone help? Laptop asset tag TC-LT-2291.
Thanks
Ganesh"""),
    ("eml_vendor_quote", "pdf", "email", "ROUTE", "vendor quotation for procurement", "serif", """
From: Sales <sales@primepackaging.in>
To: Purchase <purchase@techcorp.in>
Subject: Quotation for corrugated boxes - revised rates
Date: 03 Mar 2025

Dear Sir/Madam,
As discussed, please find our revised quotation for 5-ply corrugated boxes: Rs. 36 per box for orders
above 2,000 units, delivery within 7 working days, GST extra. Rates are valid till 31 March 2025.
Kindly share the purchase order to proceed.
Regards, Sales Team, Prime Packaging Industries"""),
    ("eml_office_closed", "docx", "email", "ARCHIVE", "information only", "sans", """
From: Admin <admin@techcorp.in>
To: All Staff <all@techcorp.in>
Subject: Office closed on Friday for Pongal
Date: 10 Jan 2025

Dear all,
The Chennai office will remain closed on Friday, 14 January for Pongal. Security staff will be on duty.
Wishing you and your families a happy Pongal!
Admin Team"""),
    ("eml_payment_photo", "jpg", "email", "ROUTE", "payment reminder for finance", "sans", """
From: Accounts <accounts@gtTraders.in>
To: Accounts Payable <ap@techcorp.in>
Subject: Payment reminder - invoice GT/2025-26/0147
Date: 06 Apr 2025

Dear Sir,
This is a gentle reminder that payment for our invoice GT/2025-26/0147 dated 03-Mar-2025 for
Rs. 50,150 is due. Kindly arrange the payment and share the UTR number once transferred.
Regards, Accounts, GT Traders & Suppliers"""),
    ("eml_tanglish_info", "docx", "email", "ARCHIVE", "information only, Tanglish", "sans", """
From: Vignesh K <vignesh.k@techcorp.in>
To: Design Team <design@techcorp.in>
Subject: tomorrow team lunch :)
Date: 20 Mar 2025

Hi all,
naalaiku team lunch at Saravana Bhavan, 1 pm. Ellarum vandhudunga, bill company pays.
Just FYI, no action needed.
Vignesh"""),
    # ── leave ───────────────────────────────────────────────────────────────────────────────────
    ("lv_letter_casual", "docx", "leave", "APPROVE", "casual leave within balance, letter format", "serif", """
To
The Manager, Finance Department
TechCorp India Pvt Ltd

Date: 05/03/2025
Subject: Request for casual leave

Respected Sir,
I request you to kindly grant me Casual Leave for 2 days from 10/03/2025 to 11/03/2025 to attend my
cousin's wedding at Madurai. My casual leave balance is 6 days.
Employee Name: Lakshmi Narayanan   Employee ID: EMP2211
Thanking you,
Yours faithfully,
Lakshmi Narayanan"""),
    ("lv_sick_no_cert_photo", "jpg", "leave", "ESCALATE", "sick leave over 2 days without medical certificate", "sans", """
LEAVE APPLICATION FORM
Application No: LV-71102
Employee Name: Ravi Shankar
Employee ID: EMP1872
Department: Operations
Date of Application: 03/03/2025
Leave Type: Sick Leave
From Date: 03/03/2025
To Date: 06/03/2025
Number of Days: 4
Reason: viral fever
Medical Certificate Attached: No
Leave Balance: Sick Leave 7"""),
    ("lv_earned_long", "pdf", "leave", "ESCALATE", "12 days is above the 10-day automatic limit", "sans", """
LEAVE APPLICATION FORM
Application No: LV-71103
Employee Name: Fathima Begum
Employee ID: EMP1650
Department: HR
Date of Application: 01/03/2025
Leave Type: Earned Leave
From Date: 17/03/2025
To Date: 28/03/2025
Number of Days: 12
Reason: family trip to Kashmir
Leave Balance: Earned Leave 21"""),
    ("lv_whatsapp_style", "png", "leave", "REJECT", "asks for more days than the balance", "poppins", """
LEAVE REQUEST
Application No: LV-71104
Employee Name: Arjun P
Employee ID: EMP2390
Date of Application: 07/03/2025
Leave Type: Casual Leave
From Date: 12/03/2025
To Date: 14/03/2025
Number of Days: 3
Reason: hometown function, amma asked me to come
Leave Balance: Casual Leave 1
pls approve sir"""),
    ("lv_maternity", "docx", "leave", "ESCALATE", "maternity leave always needs HR", "serif", """
LEAVE APPLICATION FORM
Application No: LV-71105
Employee Name: Sangeetha R
Employee ID: EMP1433
Department: Sales
Date of Application: 20/02/2025
Leave Type: Maternity Leave
From Date: 10/03/2025
To Date: 05/09/2025
Number of Days: 180
Reason: maternity
Medical Certificate Attached: Yes"""),
    ("lv_one_day", "pdf", "leave", "APPROVE", "one day casual leave within balance", "sans", """
LEAVE APPLICATION FORM
Application No: LV-71106
Employee Name: Harish Kumar
Employee ID: EMP2015
Department: IT
Date of Application: 06/03/2025
Leave Type: Casual Leave
From Date: 10/03/2025
To Date: 10/03/2025
Number of Days: 1
Reason: bank work
Leave Balance: Casual Leave 5"""),
    ("lv_backdated", "docx", "leave", "ESCALATE", "applied after the leave was taken", "sans", """
LEAVE APPLICATION FORM
Application No: LV-71107
Employee Name: Deepak Raj
Employee ID: EMP1999
Department: Operations
Date of Application: 12/03/2025
Leave Type: Casual Leave
From Date: 05/03/2025
To Date: 06/03/2025
Number of Days: 2
Reason: personal - could not inform earlier
Leave Balance: Casual Leave 4"""),
    ("lv_comp_off_scan", "png", "leave", "APPROVE", "compensatory off within balance, crooked scan", "serif", """
LEAVE APPLICATION FORM
Application No: LV-71108
Employee Name: Nithya Sree
Employee ID: EMP2288
Department: Finance
Date of Application: 04/03/2025
Leave Type: Compensatory Off
From Date: 07/03/2025
To Date: 07/03/2025
Number of Days: 1
Reason: worked on Saturday 01/03 for audit closing
Leave Balance: Compensatory Off 2"""),
    # ── reports ─────────────────────────────────────────────────────────────────────────────────
    ("rpt_sales_variance", "pdf", "report", "ESCALATE", "variance beyond 15%", "sans", """
MONTHLY SALES REPORT - FEBRUARY 2025
Report No: RPT-91201
Prepared by: Divya Raman    Reviewed by: Anand Raghavan
Region: Tamil Nadu & Kerala
Target: Rs. 1,20,00,000    Actual: Rs. 93,60,000
Variance: -22.0%
Comments: two large orders slipped to March; distributor stock-out in Kochi.
Reviewer sign-off: Anand Raghavan, 05/03/2025"""),
    ("rpt_project_ok", "docx", "report", "APPROVE", "on track, reviewed", "sans", """
PROJECT STATUS REPORT
Report No: RPT-91202
Project: Warehouse Management System rollout
Prepared by: Harish Kumar    Reviewed by: Meera Nair
Reporting period: February 2025
Overall status: On track
Budget variance: 3.5%
Milestones completed: barcode scanners installed; pilot at Sriperumbudur live.
Risks: none open
Reviewer sign-off: Meera Nair, 03/03/2025"""),
    ("rpt_incident_critical", "png", "report", "ESCALATE", "critical incident", "sans", """
INCIDENT REPORT
Report No: RPT-91203
Date of incident: 02/03/2025
Location: Data centre, Guindy
Severity: Critical
Description: power failure for 47 minutes; UPS batteries did not hold; ERP and email unavailable.
Root cause: failed battery bank (last replaced 2019).
Prepared by: Ganesh M     Reviewed by: R. Venkatesh
Reviewer sign-off: R. Venkatesh, 03/03/2025"""),
    ("rpt_hr_attrition", "docx", "report", "ESCALATE", "attrition above 20%", "serif", """
HR MONTHLY REPORT - FEBRUARY 2025
Report No: RPT-91204
Prepared by: Fathima Begum    Reviewed by: Anand Raghavan
Headcount: 412   Joiners: 9   Leavers: 14
Attrition (annualised): 24.0%
Open positions: 18
Note: most exits from the customer support team after the shift change.
Reviewer sign-off: Anand Raghavan, 04/03/2025"""),
    ("rpt_finance_no_signoff", "pdf", "report", "REJECT", "reviewer sign-off missing", "serif", """
FINANCIAL SUMMARY REPORT - Q3 FY2024-25
Report No: RPT-91205
Prepared by: Nithya Sree
Revenue: Rs. 4,82,00,000   Expenses: Rs. 4,10,00,000   Net profit: Rs. 72,00,000
Budget variance: 6.2%
Cash in bank: Rs. 1,14,00,000
Reviewer sign-off: ____________"""),
    ("rpt_inventory_photo", "jpg", "report", "ESCALATE", "4 items below reorder level", "mono", """
INVENTORY REPORT - WEEK 10
Report No: RPT-91206
Warehouse: Sriperumbudur
Prepared by: P. Senthil    Reviewed by: Meera Nair
Items below reorder level: 4
 - Corrugated boxes 5-ply   (stock 180, reorder 500)
 - Stretch film rolls       (stock 12, reorder 40)
 - Pallets                  (stock 30, reorder 60)
 - Packing tape             (stock 45, reorder 100)
Reviewer sign-off: Meera Nair, 07/03/2025"""),
    ("rpt_audit_ok", "docx", "report", "APPROVE", "one audit observation, signed off", "sans", """
INTERNAL AUDIT REPORT
Report No: RPT-91207
Area: Accounts payable process, Q3
Prepared by: Internal Audit Team    Reviewed by: Anand Raghavan
Audit findings: 1
Observation: two vendor invoices paid 3 days after the due date (no penalty charged).
Overall rating: Satisfactory
Reviewer sign-off: Anand Raghavan, 06/03/2025"""),
]


# ── rendering ──────────────────────────────────────────────────────────────────────────────────
def _lines(text):
    return textwrap.dedent(text).strip("\n").splitlines()


def write_docx(path, text, style):
    import docx
    from docx.shared import Pt
    d = docx.Document()
    st = d.styles["Normal"]
    st.font.name = "Times New Roman" if style == "serif" else "Calibri"
    st.font.size = Pt(11)
    for line in _lines(text):
        d.add_paragraph(line)
    d.save(path)


def write_pdf(path, text, style):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    font = {"serif": "Times-Roman", "mono": "Courier", "sans": "Helvetica", "poppins": "Helvetica"}[style]
    c = canvas.Canvas(str(path), pagesize=A4)
    w, h = A4
    y = h - 60
    for i, line in enumerate(_lines(text)):
        c.setFont(font.replace("-Roman", "-Bold") if i == 0 and font == "Times-Roman" else font, 13 if i == 0 else 10.5)
        c.drawString(56, y, line)
        y -= 17 if i == 0 else 14.5
    c.save()


def render_page(text, style, width=1240):
    font = ImageFont.truetype(FONTS[style], 25)
    big = ImageFont.truetype(FONTS[style], 32)
    lines = _lines(text)
    h = 120 + 40 * len(lines)
    img = Image.new("L", (width, max(h, 900)), 250)
    d = ImageDraw.Draw(img)
    y = 70
    for i, line in enumerate(lines):
        d.text((80, y), line, fill=25, font=big if i == 0 else font)
        y += 48 if i == 0 else 40
    return img


def as_scan(img, rng):
    """Crooked, slightly blurred office scan."""
    img = img.rotate(rng.uniform(-3.5, 3.5), resample=Image.Resampling.BICUBIC, expand=True, fillcolor=245)
    img = img.resize((int(img.width * 0.72), int(img.height * 0.72)), Image.Resampling.BILINEAR)
    arr = np.asarray(img).astype(np.float32) + rng.normal(0, 9, (img.height, img.width))
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.7))


def as_photo(img, rng):
    """Phone photo: perspective tilt, uneven light, rotation, JPEG-quality loss."""
    w, h = img.size
    pad = 90
    canvas = Image.new("L", (w + 2 * pad, h + 2 * pad), 110)
    canvas.paste(img, (pad, pad))
    W, H = canvas.size
    k = rng.uniform(0.025, 0.06)
    # source quad, PIL order: upper-left, lower-left, lower-right, upper-right (a slightly keystoned view)
    quad = (W * k, H * 0.01, 0, H * (1 - k * 0.3), W, H, W * (1 - k * 0.4), 0)
    canvas = canvas.transform((W, H), Image.Transform.QUAD, quad, resample=Image.Resampling.BICUBIC, fillcolor=110)
    canvas = canvas.rotate(rng.uniform(-6, 6), resample=Image.Resampling.BICUBIC, expand=True, fillcolor=105)
    arr = np.asarray(canvas).astype(np.float32)
    yy, xx = np.mgrid[0:arr.shape[0], 0:arr.shape[1]]
    light = 0.78 + 0.28 * (xx / arr.shape[1]) - 0.12 * (yy / arr.shape[0])      # shadow from one side
    arr = arr * light + rng.normal(0, 6, arr.shape)
    out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.9))
    return out.resize((int(out.width * 0.8), int(out.height * 0.8)), Image.Resampling.BILINEAR).convert("RGB")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(7)
    random.seed(7)
    rows = []
    for stem, fmt, dtype, decision, why, style, text in DOCS:
        name = f"{stem}.{fmt}"
        path = OUT / name
        if fmt == "docx":
            write_docx(path, text, style)
        elif fmt == "pdf":
            write_pdf(path, text, style)
        elif fmt == "png":
            as_scan(render_page(text, style), rng).save(path)
        else:
            as_photo(render_page(text, style), rng).save(path, quality=62)
        rows.append({"file": f"handmade/{name}", "doc_type": dtype, "expected_decision": decision,
                     "source": "handmade", "format": fmt, "why": why})
    labels = HERE / "labels.csv"
    keep = []                                   # rows of other sets (holdout, real) are kept
    if labels.exists():
        with open(labels, newline="", encoding="utf-8-sig") as f:
            keep = [r for r in csv.DictReader(f) if r.get("source") != "handmade"]
    with open(labels, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows + [{k: r.get(k, "") for k in rows[0]} for r in keep])
    print(f"Wrote {len(rows)} documents to {OUT} and labels.csv")


if __name__ == "__main__":
    main()
