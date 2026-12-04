#!/usr/bin/env python3
"""Generate the sample bank policy documents in sample-docs/ (PDF, DOCX, TXT).

The content is original and describes a fictional bank ("Aria Bank"). Each document has
several pages so that page-level citations can be demonstrated. Re-run to regenerate:
    pip install reportlab python-docx && python scripts/build_sample_docs.py
"""
from pathlib import Path

from docx import Document
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

OUT = Path(__file__).resolve().parents[1] / "sample-docs"

SAVINGS = [
    ("Aria Bank — Savings Account Terms and Conditions (Version 3.1, effective 1 April 2026)", [
        "1. Scope. These terms apply to the Regular Savings Account and the Salary Savings Account offered by Aria Bank to resident individuals.",
        "2. Minimum balance. The Regular Savings Account requires a minimum monthly average balance (MAB) of INR 5,000 for accounts held at metro and urban branches, INR 2,500 at semi-urban branches and INR 1,000 at rural branches.",
        "3. Non-maintenance charge. If the monthly average balance falls below the required level, a charge of INR 250 per month applies at metro and urban branches, INR 150 at semi-urban branches and INR 75 at rural branches. The charge never makes the balance negative.",
        "4. Salary Savings Account. A Salary Savings Account has no minimum balance requirement while salary credits continue. If no salary is credited for three consecutive months, the account is converted to a Regular Savings Account.",
        "4A. How the monthly average balance is calculated. The MAB is the sum of the end-of-day balances for each day of the calendar month divided by the number of days in that month. For example, a balance of INR 8,000 for 15 days and INR 2,000 for 15 days in a 30-day month gives an MAB of INR 5,000, which meets the metro requirement.",
        "4B. Eligibility and opening. Any resident individual aged 18 years or above can open a Regular Savings Account. Minors aged 10 years or above may open an account operated by themselves with limited features; younger minors' accounts are operated by a guardian. Accounts can be opened at a branch or digitally through video KYC.",
        "4C. Joint accounts. Savings accounts may be held jointly by up to four individuals with operating instructions of 'either or survivor', 'former or survivor', or 'jointly'. The minimum balance requirement applies to the account as a whole, not to each holder.",
        "4D. Nomination. Account holders are encouraged to register a nominee. Nomination can be added, changed or cancelled at any time through the app or at a branch, free of charge.",
        "4E. Senior citizens. Customers aged 60 years or above holding a Regular Savings Account are exempt from the non-maintenance charge for the first year after opening, and receive doorstep banking for cash withdrawal up to INR 20,000 per visit on request.",
    ]),
    ("Interest on savings balances", [
        "5. Interest rate. Interest is 2.75 percent per annum on daily balances up to INR 10 lakh and 3.25 percent per annum on the portion of the daily balance above INR 10 lakh.",
        "6. Calculation and credit. Interest is calculated on the end-of-day balance and credited quarterly, in June, September, December and March.",
        "7. Tax. Interest is subject to applicable income-tax rules. The bank does not give tax advice.",
        "7A. Example. A customer who keeps INR 12 lakh in the account for a full quarter earns interest at 2.75 percent on the first INR 10 lakh and at 3.25 percent on the remaining INR 2 lakh, calculated daily and credited at the end of the quarter.",
        "7B. Rate changes. Savings interest rates are reviewed by the bank's asset-liability committee and may change. Any change is published on the website and in the app at least 7 days before it takes effect, and applies to all balances from the effective date.",
        "7C. Sweep-in facility. Customers can opt for an auto-sweep that moves balances above INR 50,000 into fixed deposits in multiples of INR 5,000. When the savings balance is insufficient for a debit, funds are swept back from the most recent deposit first, so that interest loss is minimised.",
        "7D. Interest on closed or dormant accounts. Interest continues to be credited on dormant accounts at the applicable savings rate. On closure, interest is paid up to the day before the closure date.",
    ]),
    ("Account operations and dormancy", [
        "8. ATM usage. Savings account holders get 5 free transactions per month at Aria Bank ATMs and 3 free transactions per month at other banks' ATMs in metro locations (5 in non-metro locations). Each additional transaction costs INR 21.",
        "9. Dormant accounts. An account with no customer-initiated transaction for 24 months is classified as dormant (inoperative). To reactivate it, the customer must submit a request with updated KYC documents at any branch.",
        "10. Closure. Closing an account within 14 days of opening is free. Closure after 14 days and within 12 months attracts a charge of INR 500. Closure after 12 months is free.",
        "11. Changes. The bank will give at least 30 days' notice of any change to these terms through SMS, e-mail or the mobile app.",
    ]),
]

FEES = [
    ("Aria Bank — Schedule of Fees and Charges (effective 1 April 2026)", [
        "All charges below are exclusive of Goods and Services Tax (GST) at 18 percent unless stated otherwise.",
        "Debit cards. Classic debit card annual fee: INR 199. Platinum debit card annual fee: INR 499. Replacement of a lost or damaged card: INR 200. PIN regeneration through the app is free.",
        "Overseas card transactions. A foreign currency markup of 3.5 percent of the transaction amount applies to all purchases and payments made in a currency other than Indian Rupees, including online purchases from merchants located outside India.",
        "International ATM withdrawals. Each cash withdrawal at an ATM outside India costs INR 150 plus the 3.5 percent foreign currency markup. A balance enquiry at an ATM outside India costs INR 25.",
        "Dynamic currency conversion. If a merchant abroad offers to charge the card in Indian Rupees instead of the local currency, the merchant's own conversion rate applies and the 3.5 percent markup is still charged by the bank. Customers are advised to pay in the local currency.",
        "Enabling international usage. International usage is disabled by default on new cards. It can be enabled or disabled instantly in the app under Cards > Manage usage, at no cost. Daily international transaction limits can be set between INR 10,000 and INR 5 lakh.",
        "Credit card charges. Credit card annual fees, interest and late payment charges are listed in the separate credit card Most Important Terms and Conditions and are not covered by this schedule.",
        "Domestic card transactions. There is no markup on transactions in Indian Rupees at Indian merchants. Fuel purchases attract a 1 percent surcharge, which is waived for transactions between INR 400 and INR 4,000.",
        "Contactless payments. Contactless (tap-and-pay) transactions are allowed up to INR 5,000 per transaction without a PIN. The contactless feature can be switched off in the app.",
    ]),
    ("Payments and account services", [
        "NEFT and RTGS. NEFT and RTGS transfers made through internet banking or the mobile app are free. NEFT at a branch: INR 2.50 up to INR 10,000; INR 5 from INR 10,001 to INR 1 lakh; INR 15 from INR 1 lakh to INR 2 lakh; INR 25 above INR 2 lakh. RTGS at a branch: INR 20 for INR 2 lakh to INR 5 lakh and INR 45 above INR 5 lakh.",
        "IMPS. IMPS transfers up to INR 1,000 are free. Above INR 1,000 up to INR 1 lakh the charge is INR 5; above INR 1 lakh up to INR 5 lakh the charge is INR 15.",
        "Cheque books. The first 25 cheque leaves in a financial year are free for savings accounts. Additional cheque leaves cost INR 3 per leaf.",
        "Cheque return. A cheque issued by the customer and returned for insufficient funds costs INR 500 per instance.",
        "SMS alerts. Transaction SMS alerts cost INR 15 per quarter. E-mail alerts are free.",
        "Duplicate statement. A duplicate physical statement costs INR 100. Statements downloaded from the app are free.",
        "Cash handling at branches. Four cash transactions (deposits or withdrawals) per month at the home branch are free; each further transaction costs INR 150. Cash deposits above INR 2 lakh in a month attract INR 3.50 per INR 1,000.",
        "Standing instructions. Setting up a standing instruction is free. A standing instruction that fails because of insufficient funds costs INR 100 per failure.",
        "Demand drafts. Demand drafts cost INR 50 up to INR 10,000 and INR 3 per INR 1,000 above that, subject to a maximum of INR 10,000 per draft.",
        "Charge reversals. Customers who believe a charge was applied in error can raise a request in the app under Help > Charges; eligible charges are reversed within 7 working days.",
    ]),
]

LOANS = [
    ("Aria Bank — Personal Loan Eligibility and Documentation Policy", [
        "Purpose. This policy sets out who can apply for an unsecured personal loan and which documents are needed. Meeting the criteria does not guarantee approval; every application is assessed individually by the credit team.",
        "Age. Salaried applicants must be 21 to 58 years old at the time of application. Self-employed applicants must be 25 to 65 years old at loan maturity.",
        "Income. The minimum net monthly income is INR 25,000 for applicants living in metro cities and INR 20,000 elsewhere. Self-employed applicants need a minimum annual income of INR 4 lakh as shown in income-tax returns.",
        "Work experience. Salaried applicants need at least 2 years of total work experience, including at least 1 year with the current employer. Self-employed applicants need at least 3 years in the current business.",
        "Credit score. A credit bureau score (for example CIBIL) of 700 or above is required.",
        "Residence. Applicants must be resident Indians and must have lived at their current city of residence for at least 1 year. Non-resident Indians are not eligible for this product.",
        "Employer category. Salaried applicants employed with central or state government, public sector undertakings, listed companies or private companies rated by the bank are eligible. Employees of companies not on the bank's list may be considered with additional income verification.",
        "Co-applicants. A spouse or parent with independent income may be added as a co-applicant to increase the eligible loan amount. Both applicants must meet the credit score requirement.",
        "Ineligible applicants. Applicants with a loan written off or settled in the last 3 years, or with any account overdue by more than 90 days, are not eligible.",
        "Decision time. Pre-approved offers for existing customers are disbursed within 1 working day. Other applications receive a decision within 3 working days of receiving complete documents.",
    ]),
    ("Loan amount, tenure and charges", [
        "Loan amount. Personal loans range from INR 50,000 to INR 25 lakh. The amount offered depends on income and existing obligations; total EMIs (including the new loan) should not exceed 50 percent of net monthly income.",
        "Tenure. Repayment tenure is 12 to 60 months.",
        "Processing fee. Up to 2 percent of the loan amount, subject to a minimum of INR 1,999, plus GST.",
        "Prepayment and foreclosure. Part-prepayment is allowed after 12 EMIs have been paid, up to 25 percent of the outstanding principal once per year, free of charge. Full foreclosure after 12 EMIs carries a charge of 4 percent of the outstanding principal.",
        "Late payment. A delayed EMI attracts a penal charge of 2 percent per month on the overdue amount.",
        "Interest rate type. Personal loans carry a fixed interest rate for the full tenure. The applicable rate is shown in the sanction letter and the Key Fact Statement before the customer accepts the loan.",
        "EMI date. EMIs are debited on the 5th of each month from the customer's nominated account through an e-mandate. The first EMI is due in the month following disbursal.",
        "Cooling-off period. The customer may cancel the loan within 3 days of disbursal by repaying the principal and proportionate interest, without any foreclosure charge; the processing fee is not refunded.",
        "Insurance. Credit life insurance is optional and is not a condition for sanction of the loan.",
    ]),
    ("Documents required", [
        "Identity proof: PAN card (mandatory).",
        "Address proof: one of Aadhaar card, passport, voter ID card or driving licence.",
        "Income proof for salaried applicants: salary slips for the last 3 months and bank statements for the last 6 months showing salary credits.",
        "Income proof for self-employed applicants: income-tax returns for the last 2 years with computation of income, and audited financial statements where applicable.",
        "Photograph: one recent passport-size photograph (not required for digital applications with video KYC).",
        "Existing Aria Bank customers with completed KYC whose salary is credited to an Aria Bank account may apply in the app with only the PAN card and the last 3 months' salary slips.",
    ]),
]

DISPUTE = """=== Page 1 ===
Aria Bank - Card Transaction Dispute Procedure (Version 2.0)

1. Who can raise a dispute
Any holder of an Aria Bank debit or credit card can dispute a card transaction they do not recognise, did not authorise, were charged twice for, or for which goods or services were not received.

2. Time limit
A dispute must be raised within 30 days of the date of the statement on which the transaction first appears. Disputes raised after 30 days may not be eligible for a chargeback under card network rules.

3. How to raise a dispute
Disputes can be raised in the mobile app (Cards > Select transaction > Raise dispute), through internet banking, at any branch, or by calling the 24x7 helpline 1800-000-0000 (toll-free, fictional number for this demo). The customer receives a dispute reference number by SMS.

=== Page 2 ===
4. Blocking a card
If a card is lost, stolen or used without permission, block it immediately in the app (Cards > Block card) or through the helpline. Blocking is free and takes effect instantly.

5. Customer liability for unauthorised electronic transactions
- Reported within 3 working days of receiving the transaction alert: zero liability for the customer.
- Reported within 4 to 7 working days: the customer's liability is limited to the transaction value or INR 10,000, whichever is lower (INR 25,000 for credit cards with a limit above INR 5 lakh).
- Reported after 7 working days: liability is decided as per the bank's board-approved policy.

6. Provisional credit
For eligible unauthorised transactions reported within 7 working days, the disputed amount is credited provisionally (shadow credit) within 10 working days of the report.

=== Page 3 ===
7. Investigation and resolution
The bank investigates with the card network and the merchant's bank. Most disputes are resolved within 45 days; all disputes are resolved within 90 days of the complaint. If the dispute is decided in the customer's favour the provisional credit becomes final; otherwise it is reversed with 7 days' notice.

8. Documents
For "goods not received" or "duplicate charge" disputes, the customer should upload any order confirmation, cancellation e-mail or merchant correspondence in the app.

9. Escalation
If the customer is not satisfied with the resolution, they can escalate to the Principal Nodal Officer at grievance@ariabank.example, and after 30 days to the banking ombudsman.
"""

PRIVACY = [
    ("Aria Bank — Customer Privacy Policy", [
        "This policy explains how Aria Bank collects, uses, shares and protects personal data of customers and visitors.",
        "Data we collect: identity and contact details (name, date of birth, address, phone, e-mail), KYC documents, account and transaction data, device and app usage data, and call recordings with the customer care centre.",
        "Why we use it: to open and operate accounts, verify identity (KYC), process transactions, prevent fraud, meet legal and regulatory obligations, and — only with consent — to send marketing communications.",
    ]),
    ("Sharing, retention and security", [
        "Sharing: personal data is shared only with regulators and law-enforcement agencies when required by law, credit information companies (credit bureaus), card networks and payment systems needed to complete transactions, and service providers bound by confidentiality agreements. The bank does not sell customer data.",
        "Retention: KYC records and transaction records are retained for at least 10 years after the business relationship ends, as required by anti-money-laundering rules. Marketing preferences are deleted within 30 days of withdrawal of consent.",
        "Security: data is encrypted in transit and at rest, access is role-based, and all access to customer data is logged.",
        "The bank will never ask for your OTP, PIN, CVV or full password by phone, SMS or e-mail.",
        "Cookies and app data. The website uses essential cookies for security and optional analytics cookies only with consent. The mobile app collects device identifiers to detect fraud and to bind the app to the customer's registered device.",
        "Data breaches. If a personal-data breach is likely to harm customers, affected customers are informed without undue delay, and the regulator is notified within the time required by law.",
        "Data location. Customer data is stored in data centres located in India.",
    ]),
    ("Your rights and contact", [
        "Customers can request a copy of their personal data, ask for corrections, and withdraw consent for marketing at any time through the app (Profile > Privacy) or at a branch. Requests are answered within 30 days.",
        "Data protection officer: privacy@ariabank.example.",
    ]),
]

LOCKER = """=== Page 1 ===
Aria Bank - Safe Deposit Locker Policy (added December 2026)

1. Eligibility
Lockers are available to individuals, joint holders and companies who hold a savings or current account with Aria Bank.

2. Annual locker rent (metro and urban branches)
Small locker: INR 2,000 per year. Medium locker: INR 4,000 per year. Large locker: INR 8,000 per year. Rent at semi-urban and rural branches is 25 percent lower. Rent is collected in advance each year.

3. Security deposit
At the time of allotment the customer must open a fixed deposit equal to three years' locker rent plus the break-open charges; this deposit is held as security.

=== Page 2 ===
4. Allotment and access
Lockers are allotted in order of a branch-level wait list. Locker access is available on branch working days from 10:00 to 16:00.

5. Nomination
Individual locker holders can register up to two nominees.

6. Non-payment of rent
If rent remains unpaid for three years, the bank may break open the locker after giving notice, as per regulatory guidelines.
"""


def pdf(path: Path, pages):
    styles = getSampleStyleSheet()
    story = []
    for i, (heading, paras) in enumerate(pages):
        story.append(Paragraph(heading, styles["Title" if i == 0 else "Heading2"]))
        story.append(Spacer(1, 8))
        for p in paras:
            story.append(Paragraph(p, styles["BodyText"]))
            story.append(Spacer(1, 6))
        if i < len(pages) - 1:
            story.append(PageBreak())
    SimpleDocTemplate(str(path), pagesize=A4, title=pages[0][0], author="Aria Bank (fictional)").build(story)


def docx(path: Path, pages):
    d = Document()
    for i, (heading, paras) in enumerate(pages):
        d.add_heading(heading, level=0 if i == 0 else 1)
        for p in paras:
            d.add_paragraph(p)
        if i < len(pages) - 1:
            d.add_page_break()
    d.core_properties.author = "Aria Bank (fictional)"
    d.save(str(path))


def main():
    OUT.mkdir(exist_ok=True)
    pdf(OUT / "savings-account-terms.pdf", SAVINGS)
    pdf(OUT / "fees-and-charges-schedule.pdf", FEES)
    docx(OUT / "personal-loan-eligibility-policy.docx", LOANS)
    (OUT / "card-dispute-procedure.txt").write_text(DISPUTE, encoding="utf-8")
    docx(OUT / "privacy-policy.docx", PRIVACY)
    demo = OUT / "demo-new-document"
    demo.mkdir(exist_ok=True)
    (demo / "safe-deposit-locker-policy.txt").write_text(LOCKER, encoding="utf-8")
    for p in sorted(OUT.rglob("*.*")):
        print(f"{p.relative_to(OUT)}  {p.stat().st_size} bytes")


if __name__ == "__main__":
    main()
