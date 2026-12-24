"""Creates three FICTIONAL policies so the system can be tried before adding real ones."""
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

OUT = Path(__file__).resolve().parent.parent / "data" / "policies"
BODY = ParagraphStyle("b", fontName="Helvetica", fontSize=10, leading=14, spaceAfter=6)
CELL = ParagraphStyle("c", parent=BODY, fontSize=9, leading=11, spaceAfter=0)
HEAD = ParagraphStyle("ch", parent=CELL, fontName="Helvetica-Bold")
H1 = ParagraphStyle("h1", parent=BODY, fontName="Helvetica-Bold", fontSize=14, leading=18, spaceBefore=12)
H2 = ParagraphStyle("h2", parent=BODY, fontName="Helvetica-Bold", fontSize=10.5, spaceBefore=6)


def table(rows, widths, spans=()):
    data = [[Paragraph(c, HEAD if i == 0 else CELL) if c else "" for c in r] for i, r in enumerate(rows)]
    style = [("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.whitesmoke),
             ("VALIGN", (0, 0), (-1, -1), "TOP")] + [("SPAN", a, b) for a, b in spans]
    return Table(data, colWidths=widths, repeatRows=1, style=TableStyle(style))


def build(name, title, content):
    def footer(c, d):
        c.setFont("Helvetica", 8)
        c.drawString(56, 28, f"{title} | FICTIONAL SAMPLE - not a real insurance policy | Page {d.page}")
    story = [Paragraph(title, ParagraphStyle("t", parent=H1, fontSize=18, leading=24)),
             Paragraph("This is a fictional document made for software testing. It does not describe any real insurer or product.", BODY)]
    for x in content:
        if isinstance(x, tuple):
            story.append(Paragraph(x[1], H1 if x[0] == 1 else H2))
        elif isinstance(x, str):
            story.append(Paragraph(x, BODY))
        else:
            story += [x, Spacer(1, 8)]
    SimpleDocTemplate(str(OUT / name), pagesize=A4, title=title, invariant=1, leftMargin=56, rightMargin=56,
                      topMargin=56, bottomMargin=56).build(story, onFirstPage=footer, onLaterPages=footer)


OASIS_ROWS = [
    ["Benefit", "Basic", "Silver", "Gold"],
    ["Annual limit", "AED 150,000", "AED 500,000", "AED 2,000,000"],
    ["Area of cover", "UAE only", "UAE, GCC and Indian subcontinent", "Worldwide excluding USA and Canada"],
    ["In-patient benefits", "", "", ""],
    ["Room type", "Shared room", "Semi-private room", "Private room"],
    ["Surgery and intensive care", "Covered in full within the annual limit", "", ""],
    ["Parent accommodation for a child under 12", "Not covered", "AED 200 per night", "AED 400 per night"],
    ["Out-patient benefits", "", "", ""],
    ["GP and specialist consultation co-pay", "20% up to AED 50 per visit", "10% up to AED 50 per visit", "Nil"],
    ["Diagnostic tests including MRI and CT", "20% co-pay, pre-approval required", "10% co-pay, pre-approval required", "Nil co-pay, pre-approval required"],
    ["Prescribed medicines", "30% co-pay, limit AED 1,500 per year", "20% co-pay, limit AED 5,000 per year", "10% co-pay, limit AED 15,000 per year"],
    ["Physiotherapy", "Not covered", "6 sessions per year", "15 sessions per year"],
    ["Additional benefits", "", "", ""],
    ["Maternity - normal delivery", "AED 7,000", "AED 10,000", "AED 20,000"],
    ["Maternity - medically necessary caesarean", "AED 10,000", "AED 15,000", "AED 30,000"],
    ["Dental treatment", "Not covered", "AED 1,000 per year with 20% co-pay", "AED 3,500 per year with 20% co-pay"],
    ["Optical: frames and lenses", "Not covered", "Not covered", "AED 750 every 2 years"],
    ["Mental health out-patient care", "Not covered", "5 sessions per year", "12 sessions per year"],
]

build("oasis_health.pdf", "Oasis Health Insurance Policy", [
    (1, "1 About this policy"),
    "Oasis Health is a group and individual medical policy with three plan levels: Basic, Silver and Gold. Your certificate of insurance shows the plan that applies to you. Benefits are payable only for medically necessary treatment received during the period of insurance.",
    (1, "2 Definitions"),
    "Co-pay means the share of an eligible cost that you pay yourself at the time of treatment.",
    "Emergency means a sudden and serious change in health that needs treatment within 24 hours to avoid death or lasting damage.",
    "Pre-existing condition means any illness, injury or symptom for which you received advice or treatment, or which you knew about, in the 24 months before your first start date.",
    (1, "3 Table of benefits"),
    table(OASIS_ROWS, [150, 110, 110, 113],
          [((1, 5), (3, 5))] + [((0, i), (3, i)) for i in (3, 7, 12)]),
    (1, "4 Waiting periods"),
    (2, "4.1 Pre-existing and chronic conditions"),
    "Treatment for pre-existing and chronic conditions is covered after a waiting period of 6 months from your first start date. The waiting period does not apply if you give us a certificate of continuous cover from your previous insurer with a gap of no more than 30 days. Emergency treatment is covered from the first day.",
    (2, "4.2 Maternity"),
    "Maternity benefits are covered after a waiting period of 10 months from the start date on the Basic plan and 6 months on the Silver and Gold plans. A pregnancy that began before the start date is not covered.",
    (2, "4.3 Dental"),
    "Dental treatment is covered after a waiting period of 3 months. The waiting period does not apply to emergency dental treatment after an accident.",
    PageBreak(),
    (1, "5 General exclusions"),
    "We will not pay for the following, or for any complication that results from them, unless the table of benefits says otherwise.",
    (2, "5.1 Cosmetic treatment"),
    (2, "5.2 Infertility treatment, including IVF"),
    (2, "5.3 Weight-loss surgery"),
    "Bariatric surgery and any other treatment for obesity are excluded on all plans, whatever the body mass index.",
    (2, "5.4 Dental implants and orthodontics"),
    "Implants, braces, aligners, crowns made of precious metal and teeth whitening are excluded on all plans, including Gold.",
    (2, "5.5 Hazardous activities"),
    "Injuries from professional sport, motor racing, mountaineering that needs ropes, and scuba diving below 30 metres are excluded.",
    (2, "5.6 Experimental treatment"),
    (2, "5.7 Hearing aids and laser eye correction"),
    (1, "6 Newborn cover"),
    "A newborn child of an insured mother is covered under the mother's policy for the first 30 days from birth. You must apply to add the child as a member within those 30 days. If you do not, cover for the child ends on day 31.",
    (1, "7 Claims"),
    (2, "7.1 Direct billing"),
    "Show your member card at a network provider and pay only your co-pay. The provider requests pre-approval when it is needed.",
    (2, "7.2 Reimbursement"),
    "If you use a provider outside the network, send us the claim form, itemised invoice, medical report and proof of payment within 90 days of treatment. We refund 80% of the usual network cost. Emergency treatment is refunded at 100%.",
    (1, "8 Cancellation"),
    "You may cancel within 30 days of the start date for a full refund if no claim has been made. After that we refund the premium for the unused months, less a fee of AED 100. No refund is due once a claim has been paid.",
])

build("cedar_care.pdf", "Cedar Care Individual Medical Policy", [
    (1, "Section 1 Your cover"),
    "Cedar Care is an individual medical policy with a single level of cover. The annual limit is AED 1,000,000 for each member.",
    (2, "1.1 Hospital treatment"),
    "We pay for a semi-private room, surgery, anaesthesia, intensive care and medicines used during your stay. An excess of AED 500 applies to each admission. Planned admissions need our written approval at least 3 working days before the date of admission.",
    (2, "1.2 Treatment without a hospital stay"),
    "We pay for doctor visits, laboratory tests and scans. You pay 15% of each bill, up to AED 75 for each visit.",
    (2, "1.3 Pregnancy and childbirth"),
    "We pay up to AED 12,000 for each pregnancy, for normal or caesarean delivery. This includes up to 8 antenatal visits. Cover starts 12 months after the policy start date.",
    (2, "1.4 Teeth and eyes"),
    "Dental and optical care are not part of this policy. We pay only for emergency repair of sound natural teeth within 7 days of an accident, up to AED 2,000.",
    (2, "1.5 Cancer care"),
    "Chemotherapy, radiotherapy and biological therapy are covered up to the annual limit, with no co-insurance, when the cancer is first diagnosed after the start date.",
    (2, "1.6 Talking therapies"),
    "We pay for up to 10 sessions each year with a licensed psychologist or psychiatrist, up to AED 400 for each session.",
    (1, "Section 2 Waiting times"),
    "Conditions that you had before the start date are covered from month 13, if you told us about them on the application form. A condition that you did not tell us about is never covered.",
    (1, "Section 3 What we do not cover"),
    "We do not cover cosmetic surgery, fertility treatment, sterilisation, gender-affirming surgery, hair-loss treatment, self-prescribed medicine or vitamins.",
    "We do not cover treatment outside the UAE, except emergency treatment on a trip of up to 45 days. The limit for emergency treatment abroad is AED 100,000 for each trip.",
    "We do not cover injuries from skydiving, paragliding, bungee jumping or any race on wheels.",
    (1, "Section 4 How to claim"),
    "Send reimbursement claims through the member app within 60 days of the treatment date. We decide within 15 working days of receiving all the documents.",
])

VOYAGER_ROWS = [
    ["Benefit", "Maximum we pay", "Excess"],
    ["Emergency medical expenses abroad", "USD 500,000", "USD 100"],
    ["Emergency dental pain relief", "USD 300", "USD 50"],
    ["Medical evacuation and repatriation", "USD 250,000", "Nil"],
    ["Trip cancellation before departure", "USD 3,000", "USD 75"],
    ["Trip cut short after departure", "USD 2,000", "USD 75"],
    ["Travel delay", "USD 50 per 6 hours, up to USD 300", "First 6 hours"],
    ["Lost, stolen or damaged baggage", "USD 1,500, single item limit USD 300", "USD 50"],
    ["Delayed baggage", "USD 200 after 12 hours", "Nil"],
    ["Loss of passport", "USD 250", "Nil"],
    ["Personal liability", "USD 100,000", "USD 250"],
]
build("voyager_travel.pdf", "Voyager Travel Insurance Policy", [
    (1, "1 Who and where"),
    "Voyager Travel covers residents of the UAE aged from 3 months to 75 years on return trips of up to 90 days. Cover is worldwide. Trips to a country that the UAE government advises against visiting are not covered.",
    (1, "2 Schedule of benefits"),
    table(VOYAGER_ROWS, [190, 180, 113]),
    (1, "3 Optional cover"),
    (2, "3.1 Winter sports"),
    "If you paid the extra premium, we cover skiing and snowboarding on marked runs. Without the extra premium, winter sports injuries are not covered.",
    (2, "3.2 Cruise"),
    "If you paid the extra premium, we pay USD 100 for each port that your cruise misses, up to USD 500.",
    (1, "4 Reasons we accept for cancellation"),
    "We pay if you cancel because of the death or serious illness of you, a travelling companion or a close relative, a visa refusal that was not caused by missing documents, redundancy, or a natural disaster at your destination. A change of mind is not covered.",
    (1, "5 Exclusions"),
    "We do not pay for claims that arise from a medical condition for which you had treatment in the 12 months before you bought the policy, unless we accepted it in writing.",
    "We do not pay for claims that happen while you are under the influence of alcohol or drugs, for routine check-ups, or for pregnancy after week 28.",
    "We do not pay for valuables left unattended in a public place or in checked-in baggage. Valuables means jewellery, watches, phones, cameras and laptops.",
    (1, "6 Claims"),
    "Call our 24-hour helpline before you agree to any hospital stay. Report theft to the local police within 24 hours and send us the report. Send all claims within 30 days of your return.",
])
(OUT / "metadata.csv").write_text(
    "file,policy,insurer,type,effective,aliases\n"
    "oasis_health.pdf,Oasis Health,Sample Insurer A,health,2026-01-01,Oasis\n"
    "cedar_care.pdf,Cedar Care,Sample Insurer B,health,2026-03-01,Cedar\n"
    "voyager_travel.pdf,Voyager Travel,Sample Insurer C,travel,2026-02-01,Voyager\n", encoding="utf-8")
