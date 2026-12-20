"""
dataset/realworld/make_holdout.py
A second hand-made set of 40 documents, kept apart from the first one.

Why it exists: the first hand-made set (make_handmade.py) is used to find and fix weaknesses. Accuracy
measured on the same documents you fixed against is optimistic, so the improvement is reported on this
set, which was written before the fixes and is never used to tune rules or the classifier.

Different companies, people, label wording and layouts from both the training templates and the first
hand-made set. Expected decisions follow the default policy (README "How a document flows").

    python dataset/realworld/make_holdout.py      # writes dataset/realworld/holdout/ and its rows in labels.csv
"""
from __future__ import annotations

import csv
import random

import numpy as np

from make_handmade import HERE, as_photo, as_scan, render_page, write_docx, write_pdf

OUT = HERE / "holdout"

DOCS = [
    # ── invoices ────────────────────────────────────────────────────────────────────────────────
    ("h_inv_retail", "pdf", "invoice", "APPROVE", "valid GST invoice, 'Total Amount (Rs.)' wording", "sans", """
PRAKASH OFFICE AUTOMATION
22/4 Nungambakkam High Road, Chennai 600034
GSTIN : 33AAPFP6612C1ZM          State Code: 33
TAX INVOICE                                   Original for Recipient
Inv. No.     : POA/1187/24-25        Inv. Date : 12.02.2025
Customer PO  : PO-50981              Due on    : 14.03.2025
Billed to    : TechCorp India Pvt Ltd, Ambattur
Particulars                     HSN     Qty    Rate       Value
Canon IR2006 drum unit          8443    2      9,500.00   19,000.00
Toner cartridge NPG-59          8443    6      2,250.00   13,500.00
Taxable Amt                                              32,500.00
CGST 9%                                                   2,925.00
SGST 9%                                                   2,925.00
Total Amount (Rs.)                                       38,350.00
Rupees Thirty Eight Thousand Three Hundred Fifty only
Authorised Signatory"""),
    ("h_inv_service_photo", "jpg", "invoice", "APPROVE", "valid IGST service invoice photographed", "serif", """
TAX INVOICE (SERVICES)
CloudNest Hosting Pvt Ltd, Hyderabad
GSTIN: 36AAECC4471R1Z6
Invoice Number: CNH-INV-30442
Invoice Date: 01/03/2025
Due Date: 15/03/2025
Your PO: PO-61177
Customer: TechCorp India Pvt Ltd
SAC 998315 - Managed hosting, March 2025
Sub Total   Rs. 45,000.00
IGST @ 18%  Rs. 8,100.00
Invoice Total  Rs. 53,100.00"""),
    ("h_inv_no_gstin", "docx", "invoice", "ESCALATE", "vendor GSTIN missing", "sans", """
INVOICE
Invoice No: SV-2025-0091
Invoice Date: 21/02/2025
Due Date: 23/03/2025
PO Number: PO-58830
From: Selvam Electrical Works, Tiruppur
To: TechCorp India Pvt Ltd
Rewiring of stores block, labour and material
Sub Total  Rs. 40,000.00
CGST @ 9%  Rs. 3,600.00
SGST @ 9%  Rs. 3,600.00
Grand Total  Rs. 47,200.00
Please pay by NEFT. Thank you for the business."""),
    ("h_inv_mismatch_scan", "png", "invoice", "REJECT", "total does not equal taxable value + GST", "mono", """
TAX INVOICE
Invoice No: MK/INV/7781
Invoice Date: 09/01/2025
Due Date: 08/02/2025
PO Number: PO-47702
Seller: Mahalakshmi Packaging Industries
Seller GSTIN: 33AAEFM2290K1Z4
Bill To: TechCorp India Pvt Ltd
Corrugated boxes 5-ply x 2000
Sub Total  Rs. 64,000.00
CGST @ 6%  Rs. 3,840.00
SGST @ 6%  Rs. 3,840.00
Grand Total  Rs. 75,280.00"""),
    ("h_inv_over_limit", "pdf", "invoice", "ESCALATE", "total above the auto-approval limit", "serif", """
TAX INVOICE
Invoice No: INV-RX-2025-0418
Invoice Date: 26/02/2025
Due Date: 28/03/2025
PO Number: PO-63390
Seller: Raxon Industrial Automation Pvt Ltd
Seller GSTIN: 33AAHCR8817L1ZT
Bill To: TechCorp India Pvt Ltd, Sriperumbudur plant
Siemens S7-1500 PLC with I/O modules, installation
Sub Total  Rs. 6,95,000.00
CGST @ 9%  Rs. 62,550.00
SGST @ 9%  Rs. 62,550.00
Grand Total  Rs. 8,20,100.00"""),
    ("h_inv_due_early", "docx", "invoice", "REJECT", "due date before invoice date", "sans", """
TAX INVOICE
Invoice No: GF-1142
Invoice Date: 18/03/2025
Due Date: 01/03/2025
PO Number: PO-64021
Seller: Green Fields Caterers
Seller GSTIN: 33AAGFG7710D1Z2
Bill To: TechCorp India Pvt Ltd
Canteen services, February 2025
Sub Total  Rs. 1,10,000.00
CGST @ 2.5%  Rs. 2,750.00
SGST @ 2.5%  Rs. 2,750.00
Grand Total  Rs. 1,15,500.00"""),
    ("h_inv_round_off", "docx", "invoice", "APPROVE", "valid invoice with a round-off line", "serif", """
SHREE BALAJI STEELS
GSTIN: 33ABHFS4419N1ZC
TAX INVOICE
Invoice No: SBS/24-25/2207      Invoice Date: 10/03/2025
PO Number: PO-66104             Due Date: 09/04/2025
Bill To: TechCorp India Pvt Ltd
MS flat 40x6 - 380 kg @ Rs. 62.50
Sub Total  Rs. 23,750.00
CGST @ 9%  Rs. 2,137.50
SGST @ 9%  Rs. 2,137.50
Round off  Rs. 0.00
Grand Total  Rs. 28,025.00
for SHREE BALAJI STEELS"""),
    ("h_inv_no_po_photo", "jpg", "invoice", "ESCALATE", "no purchase order reference", "sans", """
TAX INVOICE
Invoice No: TT-88017
Invoice Date: 04/03/2025
Due Date: 03/04/2025
Seller: Thendral Travels
Seller GSTIN: 33AAKFT1182E1Z7
Bill To: TechCorp India Pvt Ltd
Airport transfers for visiting auditors, 4 trips
Sub Total  Rs. 12,000.00
CGST @ 2.5%  Rs. 300.00
SGST @ 2.5%  Rs. 300.00
Grand Total  Rs. 12,600.00"""),
    # ── contracts ───────────────────────────────────────────────────────────────────────────────
    ("h_con_amc_ok", "docx", "contract", "APPROVE", "AMC within policy, signed by both", "serif", """
ANNUAL MAINTENANCE CONTRACT
Agreement No: AMC-2025-114
This Agreement is made on 01/04/2025 between TechCorp India Pvt Ltd ("Client") and
Coolair HVAC Services ("Contractor").
Scope: quarterly servicing of 14 split AC units and breakdown support within 24 hours.
Start Date: 01/04/2025          End Date: 31/03/2026
Term: 12 months
Contract Value: Rs. 3,60,000 per annum
Termination: either party may terminate with 30 days written notice.
Liability: limited to the fees paid in the preceding 12 months.
Signed for the Client: S. Ramesh, Head - Admin
Signed for the Contractor: K. Dinesh, Proprietor"""),
    ("h_con_supply_scan", "png", "contract", "APPROVE", "supply agreement within policy, crooked scan", "sans", """
SUPPLY AGREEMENT
Agreement No: SUP-2025-208
Parties: TechCorp India Pvt Ltd and Arasu Polymers
Effective Date: 15/03/2025
Expiry Date: 14/03/2027
Term: 24 months
Annual Value: Rs. 18,00,000
Termination: 60 days notice by either party
Liability: capped at the contract value
Signed: TechCorp India Pvt Ltd - V. Shankar
Signed: Arasu Polymers - M. Arasu"""),
    ("h_con_long_term", "pdf", "contract", "ESCALATE", "term of 48 months above the limit", "serif", """
FACILITY LEASE AGREEMENT
Agreement No: LSE-2025-031
Between TechCorp India Pvt Ltd (Lessee) and Sundaram Estates (Lessor)
Premises: 6,000 sq ft warehouse, Oragadam
Start Date: 01/05/2025       End Date: 30/04/2029
Term: 48 months
Monthly rent: Rs. 1,20,000 (annual Rs. 14,40,000)
Termination: 3 months notice after a lock-in of 12 months
Liability: limited to three months rent
Signed by Lessee: V. Shankar      Signed by Lessor: R. Sundaram"""),
    ("h_con_unsigned_photo", "jpg", "contract", "REJECT", "vendor has not signed", "sans", """
SERVICE AGREEMENT
Agreement No: SRV-2025-077
Between TechCorp India Pvt Ltd and BrightClean Facility Services
Start Date: 01/04/2025     End Date: 31/03/2026
Term: 12 months
Contract Value: Rs. 9,60,000 per annum
Termination: 30 days notice
Liability: limited to one month's fees
Signed for TechCorp India Pvt Ltd: S. Ramesh
Signed for BrightClean Facility Services: ____________________"""),
    ("h_con_high_value", "docx", "contract", "ESCALATE", "annual value Rs 40 lakh above the limit", "serif", """
MASTER SERVICES AGREEMENT
Agreement No: MSA-2025-012
Between TechCorp India Pvt Ltd and Quadrant Software Labs
Start Date: 01/04/2025      End Date: 31/03/2027
Term: 24 months
Contract Value: Rs. 40,00,000 per annum
Termination: 90 days notice by either party
Liability: limited to fees paid in the last 12 months
Signed: V. Shankar (TechCorp)      Signed: Neha Kapoor (Quadrant)"""),
    ("h_con_unlimited", "docx", "contract", "ESCALATE", "unlimited liability", "sans", """
CONSULTANCY AGREEMENT
Agreement No: CNS-2025-044
Between TechCorp India Pvt Ltd and Veritas Compliance Advisors
Start Date: 10/03/2025       End Date: 09/09/2025
Term: 6 months
Fees: Rs. 6,00,000
Termination: 15 days notice
Liability: The Client's liability under this agreement shall be unlimited.
Signed: S. Ramesh        Signed: P. Iyer"""),
    ("h_con_end_before", "pdf", "contract", "REJECT", "end date before start date", "serif", """
EQUIPMENT RENTAL AGREEMENT
Agreement No: RNT-2025-019
Between TechCorp India Pvt Ltd and Hi-Lift Cranes
Start Date: 01/06/2025       End Date: 31/05/2025
Term: 12 months
Contract Value: Rs. 4,80,000
Termination: 30 days notice
Liability: limited to the rental value
Signed: V. Shankar        Signed: J. Fernandes"""),
    ("h_con_no_exit", "pdf", "contract", "ESCALATE", "no termination clause", "sans", """
SOFTWARE LICENCE AGREEMENT
Agreement No: LIC-2025-063
Between TechCorp India Pvt Ltd and Ledgerly Technologies
Start Date: 01/04/2025       End Date: 31/03/2026
Term: 12 months
Licence Fee: Rs. 7,20,000 per annum (60 users)
Support: email and phone, 9am-6pm IST
Liability: limited to the licence fee
Signed: S. Ramesh        Signed: Arvind Menon"""),
    # ── e-mails ─────────────────────────────────────────────────────────────────────────────────
    ("h_eml_legal", "pdf", "email", "ESCALATE", "advocate's legal notice", "serif", """
From: Adv. K. Sivakumar <ksivakumar.law@gmail.com>
To: legal@techcorp.in
Date: 03 Mar 2025, 11:42
Subject: Legal notice on behalf of my client M/s Annai Transports

Sir,
Under instructions from my client, I hereby serve this legal notice for non-payment of
Rs. 3,40,000 towards freight bills. If the amount is not settled within 15 days, my client will
initiate legal proceedings before the competent court without further notice.
Adv. K. Sivakumar"""),
    ("h_eml_complaint_photo", "jpg", "email", "ESCALATE", "customer complaint", "sans", """
From: Rekha Venkat <rekha.v@sunrisehospitals.in>
To: support@techcorp.in
Subject: Very poor service - third complaint this month

Hello,
This is the third time our order has been delivered damaged. Two cartons of the shipment
were crushed and the replacement promised last week never came. We are extremely unhappy
with the service and want an escalation to your manager today.
Rekha Venkat, Purchase Manager"""),
    ("h_eml_need_approval", "docx", "email", "ESCALATE", "asks for approval of spend", "sans", """
From: Karthik S <karthik.s@techcorp.in>
To: anand.r@techcorp.in
Subject: Need your approval - team offsite budget

Hi Anand,
Please approve the budget of Rs. 1,85,000 for the sales team offsite at Yercaud on 22-23 March.
Quotes from two resorts attached. Kindly confirm by Friday so we can block the rooms.
Thanks,
Karthik"""),
    ("h_eml_it_laptop", "docx", "email", "ROUTE", "IT support request", "sans", """
From: Meena Raj <meena.raj@techcorp.in>
To: helpdesk@techcorp.in
Subject: Laptop not booting after update

Hi team,
My laptop (asset TC-LT-0412) is stuck on the logo screen after last night's Windows update.
I tried restarting three times. Can someone from IT please look at it? I am on the 2nd floor.
Regards, Meena"""),
    ("h_eml_invoice_query", "pdf", "email", "ROUTE", "vendor payment query for accounts", "serif", """
From: accounts@kaveritextiles.com
To: accounts.payable@techcorp.in
Subject: Payment status of our invoice KT-2291

Dear Sir/Madam,
Kindly let us know the payment status of our invoice KT-2291 dated 05/02/2025 for Rs. 64,900.
As per terms the payment was due on 07/03/2025. Please share the UTR once processed.
Regards, Accounts Team, Kaveri Textiles"""),
    ("h_eml_newsletter", "docx", "email", "ARCHIVE", "internal newsletter, no action", "sans", """
From: Internal Communications <comms@techcorp.in>
To: all-staff@techcorp.in
Subject: TechCorp Monthly - March 2025

Hello everyone,
In this edition: our Sriperumbudur plant crossed 1 million units, welcome to the 12 new joiners,
and photos from the Women's Day celebration. The cricket tournament registrations open next week.
Happy reading!"""),
    ("h_eml_holiday", "png", "email", "ARCHIVE", "holiday notice, information only", "poppins", """
From: HR Team <hr@techcorp.in>
To: all-staff@techcorp.in
Subject: Office holiday on 14 April - Tamil New Year

Dear all,
Please note the office will remain closed on Monday, 14 April 2025 for Tamil New Year.
Plant shifts will follow the separate roster shared by the plant HR.
Wishing everyone a happy Puthandu!
HR Team"""),
    ("h_eml_hr_payslip", "docx", "email", "ROUTE", "payslip query for HR", "sans", """
From: Sathish Kumar <sathish.k@techcorp.in>
To: hr@techcorp.in
Subject: February payslip - PF deduction wrong

Hi HR,
In my February payslip the PF deduction is shown as Rs. 3,600 but my basic has not changed,
so it should be Rs. 2,880. Can you please check and correct it in the next payroll?
Employee ID: EMP1764
Thanks, Sathish"""),
    # ── leave ───────────────────────────────────────────────────────────────────────────────────
    ("h_lv_form_ok", "pdf", "leave", "APPROVE", "casual leave within balance, different form labels", "sans", """
APPLICATION FOR LEAVE
Ref No: LV-82011
Name of Employee: Gowtham R          Emp Code: EMP2471
Department: Production
Applied on: 03/03/2025
Type of Leave: Casual Leave
Leave Period: 06/03/2025 to 07/03/2025
No. of days: 2
Purpose: house shifting
Available Balance: Casual Leave 8
Signature of Employee: Gowtham R"""),
    ("h_lv_email_style", "docx", "leave", "APPROVE", "one-day sick leave asked by e-mail", "sans", """
From: Priyanka S <priyanka.s@techcorp.in>
To: manager.it@techcorp.in
Subject: Sick leave today - 11/03/2025

Hi Sir,
I am not feeling well (fever and cold) so I will not be able to come to office today.
Kindly grant me 1 day sick leave for 11/03/2025. I have 5 sick leaves remaining.
Employee ID: EMP2533
Thanks, Priyanka"""),
    ("h_lv_over_balance", "docx", "leave", "REJECT", "asks for 4 days with only 2 left", "serif", """
LEAVE APPLICATION FORM
Application No: LV-82013
Employee Name: Mohan Das
Employee ID: EMP1820
Department: Stores
Date of Application: 05/03/2025
Leave Type: Casual Leave
From Date: 17/03/2025
To Date: 20/03/2025
Number of Days: 4
Reason: native place temple festival
Leave Balance: Casual Leave 2"""),
    ("h_lv_sick_long_photo", "jpg", "leave", "ESCALATE", "5 days sick leave, no certificate", "sans", """
LEAVE APPLICATION FORM
Application No: LV-82014
Employee Name: Swetha N
Employee ID: EMP2390
Leave Type: Sick Leave
Date of Application: 10/03/2025
From Date: 10/03/2025
To Date: 14/03/2025
Number of Days: 5
Reason: chickenpox
Medical Certificate Attached: No
Leave Balance: Sick Leave 9"""),
    ("h_lv_paternity", "pdf", "leave", "ESCALATE", "paternity leave needs HR", "serif", """
LEAVE APPLICATION FORM
Application No: LV-82015
Employee Name: Aravind K
Employee ID: EMP1688
Department: Quality
Date of Application: 01/03/2025
Leave Type: Paternity Leave
From Date: 15/03/2025
To Date: 28/03/2025
Number of Days: 14
Reason: birth of child"""),
    ("h_lv_long_el", "png", "leave", "ESCALATE", "15 days earned leave above the automatic limit", "sans", """
LEAVE APPLICATION FORM
Application No: LV-82016
Employee Name: Bhavani Shankar
Employee ID: EMP1302
Department: Finance
Date of Application: 20/02/2025
Leave Type: Earned Leave
From Date: 10/04/2025
To Date: 24/04/2025
Number of Days: 15
Reason: travel abroad to visit son
Leave Balance: Earned Leave 26"""),
    ("h_lv_backdated", "docx", "leave", "ESCALATE", "applied after the leave dates", "sans", """
LEAVE APPLICATION FORM
Application No: LV-82017
Employee Name: Kavin Raj
Employee ID: EMP2610
Department: Logistics
Date of Application: 20/03/2025
Leave Type: Casual Leave
From Date: 13/03/2025
To Date: 14/03/2025
Number of Days: 2
Reason: sudden family emergency at Trichy
Leave Balance: Casual Leave 6"""),
    ("h_lv_one_day_scan", "png", "leave", "APPROVE", "one day casual leave within balance, scan", "mono", """
LEAVE APPLICATION FORM
Application No: LV-82018
Employee Name: Janani V
Employee ID: EMP2702
Department: Sales
Date of Application: 07/03/2025
Leave Type: Casual Leave
From Date: 12/03/2025
To Date: 12/03/2025
Number of Days: 1
Reason: parent-teacher meeting
Leave Balance: Casual Leave 3"""),
    # ── reports ─────────────────────────────────────────────────────────────────────────────────
    ("h_rpt_sales_ok", "pdf", "report", "APPROVE", "variance within limit, approved", "sans", """
REGIONAL SALES REVIEW - FEBRUARY 2025
Report No: RPT-93101
Region: Karnataka
Prepared by: Nikhil Rao
Target: Rs. 80,00,000     Achieved: Rs. 76,80,000
Variance: -4.0%
Highlights: two new distributors in Hubli; collections on time.
Approved by: Anand Raghavan, 06/03/2025"""),
    ("h_rpt_sales_bad", "docx", "report", "ESCALATE", "variance 18% beyond the limit", "serif", """
MONTHLY SALES REPORT - FEBRUARY 2025
Report No: RPT-93102
Region: Andhra Pradesh & Telangana
Prepared by: Sravani K     Reviewed by: Anand Raghavan
Target: Rs. 1,00,00,000   Actual: Rs. 82,00,000
Variance: -18.0%
Comments: dealer in Vijayawada stopped orders after a pricing dispute.
Reviewer sign-off: Anand Raghavan, 05/03/2025"""),
    ("h_rpt_project_unsigned", "docx", "report", "REJECT", "reviewer sign-off missing", "sans", """
PROJECT STATUS REPORT
Report No: RPT-93103
Project: Plant 2 solar rooftop
Prepared by: Vignesh T
Reporting period: February 2025
Overall status: On track
Budget variance: 2.0%
Reviewer sign-off: pending"""),
    ("h_rpt_incident_low", "pdf", "report", "APPROVE", "low-severity incident, reviewed", "sans", """
INCIDENT REPORT
Report No: RPT-93104
Date of incident: 27/02/2025
Location: Canteen, Block B
Severity: Low
Description: water leakage from a pantry tap; floor mopped, plumber fixed it the same day.
Prepared by: Facilities desk     Reviewed by: S. Ramesh
Reviewer sign-off: S. Ramesh, 28/02/2025"""),
    ("h_rpt_incident_high_photo", "jpg", "report", "ESCALATE", "high-severity incident", "serif", """
INCIDENT REPORT
Report No: RPT-93105
Date of incident: 08/03/2025
Location: Press shop, Line 3
Severity: High
Description: operator's hand caught in the guard of a 60-ton press; first aid given, taken to hospital.
Prepared by: Safety Officer     Reviewed by: Plant Head
Reviewer sign-off: R. Kannan, 08/03/2025"""),
    ("h_rpt_attrition_ok", "png", "report", "APPROVE", "attrition within limit, reviewed", "sans", """
HR MONTHLY REPORT - FEBRUARY 2025
Report No: RPT-93106
Prepared by: HR Analytics     Reviewed by: Fathima Begum
Headcount: 418   Joiners: 12   Leavers: 4
Attrition (annualised): 11.5%
Open positions: 9
Reviewer sign-off: Fathima Begum, 04/03/2025"""),
    ("h_rpt_audit_many", "docx", "report", "ESCALATE", "5 audit findings above the limit", "serif", """
INTERNAL AUDIT REPORT
Report No: RPT-93107
Area: Stores and inventory, Q3
Prepared by: Internal Audit Team     Reviewed by: Anand Raghavan
Audit findings: 5
Observations: stock register not updated daily; 3 GRNs without QC stamp; scrap sale without approval.
Overall rating: Needs improvement
Reviewer sign-off: Anand Raghavan, 07/03/2025"""),
    ("h_rpt_inventory_ok", "pdf", "report", "APPROVE", "1 item below reorder level, within limit", "mono", """
INVENTORY REPORT - WEEK 11
Report No: RPT-93108
Warehouse: Hosur
Prepared by: M. Prabhu     Reviewed by: Meera Nair
Items below reorder level: 1
 - Shrink wrap rolls  (stock 20, reorder 30)
Reviewer sign-off: Meera Nair, 14/03/2025"""),
]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(23)
    random.seed(23)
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
        rows.append({"file": f"holdout/{name}", "doc_type": dtype, "expected_decision": decision,
                     "source": "holdout", "format": fmt, "why": why})
    labels = HERE / "labels.csv"
    keep = []
    if labels.exists():
        with open(labels, newline="", encoding="utf-8-sig") as f:
            keep = [r for r in csv.DictReader(f) if r.get("source") != "holdout"]
    with open(labels, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows([{k: r.get(k, "") for k in rows[0]} for r in keep] + rows)
    print(f"Wrote {len(rows)} documents to {OUT}; labels.csv now has {len(keep) + len(rows)} rows")


if __name__ == "__main__":
    main()
