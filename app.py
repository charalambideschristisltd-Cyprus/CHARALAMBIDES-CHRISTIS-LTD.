from flask import Flask, render_template, request, send_file, flash, redirect, url_for, session, abort
import sqlite3
import re
import os
import secrets
from functools import wraps
from pathlib import Path
from io import BytesIO
from datetime import date, datetime
import calendar
from zoneinfo import ZoneInfo
from werkzeug.security import generate_password_hash, check_password_hash
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, Flowable, Image as RLImage
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.graphics import renderPDF
import json
import shutil

APP_DIR = Path(__file__).resolve().parent
# Render persistent disk is mounted at /var/data. Locally, keep using the project DB.
DB_DIR = Path(os.environ.get("DB_DIR", str(APP_DIR)))
DB_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DB_DIR / "job_offers.db"
# On the first Render deployment, seed the persistent disk with the included database.
# Once the disk DB exists, never overwrite it during deploy/restart.
if DB_PATH.resolve() != (APP_DIR / "job_offers.db").resolve() and not DB_PATH.exists():
    bundled_db = APP_DIR / "job_offers.db"
    if bundled_db.exists():
        shutil.copy2(bundled_db, DB_PATH)
LOGO_PATH = APP_DIR / "static" / "company-logo.png"
STAMP_PATH = APP_DIR / "static" / "company-stamp-authorized.png"
SIGNATURE_PATH = APP_DIR / "static" / "signature-authorized.png"
COMPANY_STAMP_PATH = APP_DIR / "static" / "company-stamp-authorized.png"
FONT_REGULAR = APP_DIR / "static" / "DejaVuSans.ttf"
FONT_BOLD = APP_DIR / "static" / "DejaVuSans-Bold.ttf"
pdfmetrics.registerFont(TTFont("GreekSans", str(FONT_REGULAR)))
pdfmetrics.registerFont(TTFont("GreekSans-Bold", str(FONT_BOLD)))
app = Flask(__name__)
app.secret_key = os.environ.get("CHARALAMBIDES_SECRET_KEY") or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")


def get_db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with get_db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS offers (
            id INTEGER PRIMARY KEY AUTOINCREMENT, ref_no TEXT UNIQUE,
            created_on TEXT NOT NULL, full_name TEXT NOT NULL, passport_no TEXT NOT NULL,
            date_of_birth TEXT, nationality TEXT, job_title TEXT NOT NULL, salary TEXT NOT NULL,
            working_hours TEXT, contract_duration TEXT, joining_date TEXT, work_location TEXT,
            accommodation TEXT, benefits TEXT)""")
        cols = {r[1] for r in con.execute("PRAGMA table_info(offers)").fetchall()}
        migrations = {
            "date_of_birth": "TEXT", "status": "TEXT NOT NULL DEFAULT 'PENDING'",
            "reviewed_by": "TEXT", "reviewer_title": "TEXT", "reviewed_at": "TEXT",
            "decision_note": "TEXT", "issued_at": "TEXT"
        }
        for name, kind in migrations.items():
            if name not in cols:
                con.execute(f"ALTER TABLE offers ADD COLUMN {name} {kind}")
        con.execute("""CREATE TABLE IF NOT EXISTS admins (
            id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL,
            full_name TEXT NOT NULL, designation TEXT NOT NULL,
            password_hash TEXT NOT NULL, created_at TEXT NOT NULL)""")


def csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)
    return session["csrf_token"]


@app.context_processor
def inject_csrf():
    return {"csrf_token": csrf_token}


@app.before_request
def protect_post_forms():
    # Public reference lookup is read-only; keep it available independently of admin sessions.
    if request.endpoint == "verify_offer":
        return
    if request.method == "POST":
        sent = request.form.get("csrf_token", "")
        expected = session.get("csrf_token", "")
        if not sent or not expected or not secrets.compare_digest(sent, expected):
            abort(400, description="Invalid or expired form token. Please go back, refresh, and try again.")


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("admin_id"):
            flash("Please log in with the employer's authorized reviewer account.")
            return redirect(url_for("login", next=request.path))
        return fn(*args, **kwargs)
    return wrapper


def admin_count():
    with get_db() as con:
        return con.execute("SELECT COUNT(*) FROM admins").fetchone()[0]


CYPRUS_TZ = ZoneInfo("Europe/Nicosia")


def cyprus_now():
    return datetime.now(CYPRUS_TZ)


def english_date(day):
    months = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
    return f"{day.day} {months[day.month-1]} {day.year}"


def add_one_month(day):
    """Return the same calendar day next month, clamped to month-end."""
    month_index = day.month  # next month as a 1-based month
    year = day.year
    if month_index == 12:
        year += 1
        month_index = 1
    else:
        month_index += 1
    return date(year, month_index, min(day.day, calendar.monthrange(year, month_index)[1]))


def format_cyprus_timestamp(value):
    """Display stored approval timestamps in Cyprus local time."""
    raw = str(value or "").strip()
    if not raw:
        return "Not recorded"
    for fmt in ("%d %B %Y %H:%M Pacific Standard Time", "%d %B %Y %H:%M PST"):
        try:
            dt = datetime.strptime(raw, fmt).replace(tzinfo=ZoneInfo("America/Los_Angeles"))
            return dt.astimezone(CYPRUS_TZ).strftime("%d %B %Y, %H:%M (Cyprus time, %Z)")
        except ValueError:
            pass
    if raw.endswith(" EET") or raw.endswith(" EEST"):
        return raw + " (Cyprus time)"
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=CYPRUS_TZ)
        return dt.astimezone(CYPRUS_TZ).strftime("%d %B %Y, %H:%M (Cyprus time, %Z)")
    except ValueError:
        return raw


def format_salary(value):
    """Normalize stored/input salary to one clear display format."""
    match = re.search(r"[0-9][0-9,]*(?:\.[0-9]{1,2})?", str(value or ""))
    if not match:
        return str(value or "Not specified")
    amount = float(match.group(0).replace(",", ""))
    amount_text = f"{amount:,.2f}" if not amount.is_integer() else f"{amount:,.0f}"
    return f"€{amount_text}"


class QRCodeFlowable(Flowable):
    def __init__(self, data, size=43*mm):
        super().__init__()
        self.data, self.width, self.height = data, size, size

    def draw(self):
        qr = QrCodeWidget(self.data, barLevel="L")
        x1, y1, x2, y2 = qr.getBounds()
        drawing = Drawing(self.width, self.height,
            transform=[self.width/(x2-x1), 0, 0, self.height/(y2-y1), 0, 0])
        drawing.add(qr)
        renderPDF.draw(drawing, self.canv, 0, 0)


class NumberedCanvas(Canvas):
    """Render accurate Page X of Y footers after ReportLab knows the page count."""
    def __init__(self, *args, **kwargs):
        Canvas.__init__(self, *args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total_pages = len(self._saved_page_states)
        for page_number, state in enumerate(self._saved_page_states, start=1):
            self.__dict__.update(state)
            self.setFillColor(colors.HexColor("#555B66"))
            self.setFont("GreekSans", 7.2)
            self.drawRightString(A4[0]-18*mm, 7*mm, f"Page {page_number} of {total_pages}")
            Canvas.showPage(self)
        Canvas.save(self)


def _make_pdf_source(row):
    """Create the three-page employment agreement and show its real workflow status."""
    buffer = BytesIO()
    is_approved = False
    document_label = "OFFER GENERATED"
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=18*mm, leftMargin=18*mm,
        topMargin=43*mm, bottomMargin=22*mm,
        title=f"Employment Offer - {row['full_name']}", author="Charalambides Christis Ltd.")
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="DocHeading", parent=styles["Title"], fontName="GreekSans-Bold", fontSize=15,
        leading=18, textColor=colors.HexColor("#102B78"), alignment=TA_CENTER, spaceBefore=2, spaceAfter=10))
    styles.add(ParagraphStyle(name="PageHeading", parent=styles["Heading1"], fontName="GreekSans-Bold", fontSize=13,
        leading=16, textColor=colors.HexColor("#102B78"), alignment=TA_CENTER, spaceBefore=2, spaceAfter=10))
    styles.add(ParagraphStyle(name="BodySmall", parent=styles["BodyText"], fontName="GreekSans", fontSize=9.2, leading=13, spaceAfter=7))
    styles.add(ParagraphStyle(name="SectionHead", parent=styles["Heading2"], fontName="GreekSans-Bold", fontSize=10, leading=12,
        textColor=colors.HexColor("#006B3C"), spaceBefore=8, spaceAfter=4))
    styles.add(ParagraphStyle(name="Tiny", parent=styles["BodyText"], fontName="GreekSans", fontSize=8.4, leading=11))
    styles.add(ParagraphStyle(name="StatusNote", parent=styles["BodyText"], fontName="GreekSans", fontSize=8.1, leading=10.5,
        textColor=colors.HexColor("#6B4B16")))

    def para(value, style="BodySmall"):
        from xml.sax.saxutils import escape
        return Paragraph(escape(str(value or "—")), styles[style])

    def section(title, text):
        return [Paragraph(title, styles["SectionHead"]), para(text)]

    def header_footer(canvas, pdf_doc):
        canvas.saveState()
        page_w, page_h = A4
        if LOGO_PATH.exists():
            canvas.drawImage(str(LOGO_PATH), 18*mm, page_h-36*mm, width=45*mm, height=21*mm,
                            preserveAspectRatio=True, anchor="c", mask="auto")
        canvas.setFillColor(colors.HexColor("#102B78")); canvas.setFont("GreekSans-Bold", 9.8)
        canvas.drawString(68*mm, page_h-19*mm, "CHARALAMBIDES CHRISTIS LTD.")
        canvas.setFillColor(colors.HexColor("#333333")); canvas.setFont("GreekSans", 7.7)
        for i, line in enumerate(["Nisou Industrial Area, 347 Lemesos Avenue", "2571 Lefkosia, Cyprus",
                                  "Tel: +357 7000MILK (6455)  |  Fax: +357 22443045"]):
            canvas.drawString(68*mm, page_h-(24+i*4)*mm, line)
        canvas.setStrokeColor(colors.HexColor("#006B3C")); canvas.setLineWidth(1.1)
        canvas.line(18*mm, page_h-37*mm, page_w-18*mm, page_h-37*mm)
        canvas.setStrokeColor(colors.HexColor("#D5D9E0")); canvas.line(18*mm, 17*mm, page_w-18*mm, 17*mm)
        canvas.setFillColor(colors.HexColor("#6B4B16")); canvas.setFont("GreekSans-Bold", 7.4)
        footer = "COMPANY-ISSUED OFFER - SCAN QR TO VERIFY REFERENCE"
        canvas.drawCentredString(page_w/2, 12*mm, footer)
        canvas.setFillColor(colors.HexColor("#555B66")); canvas.setFont("GreekSans", 7.2)
        canvas.drawString(18*mm, 7*mm, "Cyprus time: " + cyprus_now().strftime("%d/%m/%Y %H:%M %Z"))
        canvas.restoreState()

    story = []
    label = "ISSUED"
    status_box = Table([[Paragraph("<b>VERIFIABLE COMPANY JOB OFFER</b> — This offer is recorded in the company offer register. Scan the QR code or enter the reference number online to verify the recorded offer details.", styles["StatusNote"])]], colWidths=[174*mm])
    status_box.setStyle(TableStyle([("BACKGROUND", (0,0), (-1,-1), colors.HexColor("#FFF4E5")),
        ("BOX", (0,0), (-1,-1), .7, colors.HexColor("#D59B42")),
        ("LEFTPADDING", (0,0), (-1,-1), 8), ("RIGHTPADDING", (0,0), (-1,-1), 8),
        ("TOPPADDING", (0,0), (-1,-1), 6), ("BOTTOMPADDING", (0,0), (-1,-1), 6)]))
    story += [status_box, Paragraph("EMPLOYMENT OFFER", styles["DocHeading"])]
    meta = [
        [para("Employee", "Tiny"), para(row["full_name"], "Tiny"), para("Offer date", "Tiny"), para(row["created_on"], "Tiny")],
        [para("Passport number", "Tiny"), para(row["passport_no"], "Tiny"), para("Date of birth", "Tiny"), para(row["date_of_birth"] or "Not provided", "Tiny")],
        [para("Reference number", "Tiny"), para(row["ref_no"], "Tiny"), para("Nationality", "Tiny"), para(row["nationality"] or "Pakistani", "Tiny")],
    ]
    t = Table(meta, colWidths=[25*mm, 59*mm, 27*mm, 63*mm])
    t.setStyle(TableStyle([("BACKGROUND", (0,0), (-1,-1), colors.HexColor("#EEF1F5")), ("GRID", (0,0), (-1,-1), .5, colors.HexColor("#AAB1BC")),
        ("VALIGN", (0,0), (-1,-1), "MIDDLE"), ("LEFTPADDING", (0,0), (-1,-1), 6),
        ("TOPPADDING", (0,0), (-1,-1), 6), ("BOTTOMPADDING", (0,0), (-1,-1), 6)]))
    story += [t, Spacer(1, 4*mm)]
    from xml.sax.saxutils import escape
    emp = escape(row["full_name"])
    intro = ("This job offer is issued by <b>Charalambides Christis Ltd.</b> (the Employer) "
             f"to <b>{emp}</b> (the Employee). The terms stated in this offer are subject to the final employment agreement and any statutory requirements applicable in the Republic of Cyprus.")
    story.append(Paragraph(intro, styles["BodySmall"]))
    story.append(Paragraph("1. EMPLOYMENT DETAILS", styles["SectionHead"]))
    try:
        joining = ("Proposed: " + english_date(date.fromisoformat(row["joining_date"])) + " (subject to all required permits being issued and written confirmation)") if row["joining_date"] else "After all required Cyprus work, residence and entry authorizations are issued; the exact date will be agreed in writing"
    except (ValueError, TypeError):
        joining = ("Proposed: " + row["joining_date"] + " (subject to all required permits being issued and written confirmation)") if row["joining_date"] else "After all required Cyprus work, residence and entry authorizations are issued; the exact date will be agreed in writing"
    job_title = row["job_title"]
    details = [("Job position", job_title), ("Work location", row["work_location"] or "Nisou Industrial Area, 347 Lemesos Ave, 2571 Lefkosia, Cyprus"),
        ("Employment type", "Full-time, subject to the final written contract"), ("Contract duration", row["contract_duration"] or "2 years"),
        ("Proposed start date", joining), ("Monthly salary", format_salary(row["salary"]) + " gross per month"),
        ("Working hours", "8 hours per day; schedule to be confirmed")]
    dt = Table([[para(k, "Tiny"), para(v, "Tiny")] for k,v in details], colWidths=[45*mm,129*mm])
    dt.setStyle(TableStyle([("GRID", (0,0), (-1,-1), .5, colors.HexColor("#AAB1BC")), ("BACKGROUND", (0,0), (0,-1), colors.HexColor("#EEF1F5")),
        ("VALIGN", (0,0), (-1,-1), "TOP"), ("LEFTPADDING", (0,0), (-1,-1), 7),
        ("TOPPADDING", (0,0), (-1,-1), 6), ("BOTTOMPADDING", (0,0), (-1,-1), 6)]))
    story += [dt, Spacer(1, 3*mm)]
    story += section("2. DUTIES AND PLACE OF WORK", f"The Employee is offered employment as {job_title}. The Employee will carry out the duties normally associated with this position and other reasonable, related duties assigned by the Employer. The normal place of work is {row['work_location'] or 'Nisou Industrial Area, 347 Lemesos Ave, 2571 Lefkosia, Cyprus'}. Any material change to the position or normal work location will be communicated to the Employee in writing.")
    story += section("3. EMPLOYMENT PARTICULARS AND AUTHORIZATION", "This offer records the principal terms of the proposed employment. The parties will set out the complete employment particulars in the written employment agreement before the Employee starts work. Employment is conditional upon the Employee obtaining the work, residence and entry permissions required by the authorities of the Republic of Cyprus.")

    story += [PageBreak(), Paragraph("TERMS AND CONDITIONS OF EMPLOYMENT", styles["PageHeading"])]
    story += section("4. SALARY AND PAYMENT", f"The gross basic salary offered for this position is {format_salary(row['salary'])} per month, payable through the Employer's normal payroll process and subject to applicable statutory deductions. The payment date, payment method and any applicable overtime rate will be recorded in the written employment agreement. The meal allowance is additional and is set out in Clause 7.")
    story += section("5. WORKING HOURS, REST AND OVERTIME", f"The normal working hours for this position are {row['working_hours'] or '8 hours per day'}. The weekly work schedule, rest periods and any overtime arrangements will be agreed in the written employment agreement. All working hours, rest periods and overtime payments will be administered in accordance with applicable Cyprus employment law.")
    story += section("6. ACCOMMODATION AND MEALS", "The Employer will provide accommodation to the Employee. The Employer will also provide one (1) meal per day.")
    story += section("7. BENEFITS AND ADDITIONAL TERMS", "In addition to the agreed monthly salary, the Employee will receive a fixed meal allowance of two hundred euros (€200) per month. This allowance is additional to the salary and will not be offset against it. Any other benefits or additional terms must be agreed separately in writing.")
    story += section("8. LEAVE AND PUBLIC HOLIDAYS", "The Employee will be entitled to annual leave, public holidays, sick leave and other statutory leave in accordance with the laws of the Republic of Cyprus and the written employment agreement. Leave requests will be submitted and recorded through the Employer's normal absence-management procedure.")
    story += section("9. DEDUCTIONS AND PAYROLL", "Any salary deduction must be lawful, explained to the Employee and recorded on the relevant payslip. Statutory payroll contributions and taxes will be handled as required by applicable law.")
    story += section("10. HEALTH, SAFETY AND INSURANCE", "The Employer will maintain the workplace health and safety arrangements and statutory employer insurance required under the laws of the Republic of Cyprus. The Employee is expected to follow the Employer's reasonable health and safety instructions and report workplace hazards or incidents promptly.")

    story += [PageBreak(), Paragraph("FINAL TERMS AND ACCEPTANCE", styles["PageHeading"])]
    story += section("11. TRAVEL AND ARRIVAL ARRANGEMENTS", "Airfare to Cyprus, airport collection, local transportation and other relocation expenses are not included in this offer unless the Employer and Employee expressly agree otherwise in a separate written document. The Employee should retain any written confirmation of travel or relocation support agreed by the parties.")
    story += section("12. GOVERNING LAW AND DISPUTES", "The employment relationship is governed by the applicable laws of the Republic of Cyprus. Any dispute or employment-related issue will be handled in accordance with the procedures and competent authorities provided for by applicable law.")
    story += section("13. ENTIRE AGREEMENT AND AMENDMENTS", "This offer summarizes the proposed principal terms of employment and is to be read together with the written employment agreement. Any change to the agreed terms will take effect only when recorded in writing and accepted by both parties. Nothing in this offer limits either party's rights or obligations under mandatory Cyprus employment law.")
    story += [Spacer(1, 4*mm), Paragraph("SIGNATURES", styles["SectionHead"])]
    offer_date = row["created_on"] or english_date(cyprus_now().date())
    # Use a fixed-height nested table for the employer signature and stamp.
    # This prevents image/text flowables from overlapping in the PDF cell.
    # Keep the signature and stamp areas blank for an authorized representative
    # to sign and apply the genuine company stamp. This avoids OCR-like artifacts
    # from low-resolution embedded signature/stamp artwork.
    stamp_area = Table([[Paragraph("", styles["Tiny"])]], colWidths=[68*mm], rowHeights=[23*mm])
    stamp_area.setStyle(TableStyle([("BOX", (0,0), (-1,-1), .6, colors.HexColor("#AAB1BC"))]))
    employer_rows = [
        [Paragraph("<b>AUTHORIZED EMPLOYER REPRESENTATIVE</b>", styles["Tiny"])],
        [Paragraph("Authorized signature: __________________________________", styles["Tiny"])],
        [Paragraph("Company stamp (to be applied by the authorized representative):", styles["Tiny"])],
        [stamp_area],
        [Paragraph("Date of issue: " + escape(offer_date), styles["Tiny"])],
    ]
    employer_cell = Table(employer_rows, colWidths=[73*mm], rowHeights=[8*mm, 12*mm, 9*mm, 25*mm, 8*mm])
    employer_cell.setStyle(TableStyle([
        ("VALIGN", (0,0), (-1,-1), "MIDDLE"),
        ("LEFTPADDING", (0,0), (-1,-1), 1), ("RIGHTPADDING", (0,0), (-1,-1), 1),
        ("TOPPADDING", (0,0), (-1,-1), 1), ("BOTTOMPADDING", (0,0), (-1,-1), 1),
    ]))
    employee_cell = Table([[Paragraph("<b>EMPLOYEE ACCEPTANCE</b>", styles["Tiny"])],
        [Paragraph(escape(row["full_name"]) + "<br/>Passport number: " + escape(row["passport_no"]) + "<br/>Date: __________________", styles["Tiny"])],
        [Paragraph("Employee signature: __________________________", styles["Tiny"])]],
        colWidths=[73*mm], rowHeights=[10*mm, 22*mm, 15*mm])
    employee_cell.setStyle(TableStyle([("VALIGN", (0,0), (-1,-1), "TOP"),
        ("LEFTPADDING", (0,0), (-1,-1), 1), ("RIGHTPADDING", (0,0), (-1,-1), 1),
        ("TOPPADDING", (0,0), (-1,-1), 2), ("BOTTOMPADDING", (0,0), (-1,-1), 2)]))
    signatures = Table([[Paragraph("<b>FOR THE EMPLOYER</b>", styles["Tiny"]), Paragraph("<b>EMPLOYEE</b>", styles["Tiny"])],
        [[employer_cell][0], [employee_cell][0]]], colWidths=[87*mm,87*mm], rowHeights=[9*mm, 82*mm])
    signatures.setStyle(TableStyle([("BOX", (0,0), (-1,-1), .6, colors.HexColor("#AAB1BC")), ("INNERGRID", (0,0), (-1,-1), .5, colors.HexColor("#AAB1BC")),
        ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#EEF1F5")), ("VALIGN", (0,0), (-1,-1), "TOP"),
        ("LEFTPADDING", (0,0), (-1,-1), 7), ("RIGHTPADDING", (0,0), (-1,-1), 7),
        ("TOPPADDING", (0,0), (-1,-1), 5), ("BOTTOMPADDING", (0,0), (-1,-1), 5)]))
    story.append(signatures)
    story.append(Spacer(1, 3*mm))
    # QR points to a public verification endpoint; never embed passport data in the QR.
    public_base = os.environ.get("CHARALAMBIDES_PUBLIC_URL", "https://charalambides-christis-ltd.onrender.com").rstrip("/")
    verify_url = f"{public_base}{url_for('verify_offer', ref_no=row['ref_no'])}"
    qr_data = verify_url
    qr_block = Table([[QRCodeFlowable(qr_data, size=39*mm), Paragraph(
        "<b>OFFER VERIFICATION</b><br/>Scan this QR code to verify the reference number against the company offer register and view the recorded offer details.", styles["Tiny"])]],
        colWidths=[45*mm,129*mm])
    qr_block.setStyle(TableStyle([("BOX", (0,0), (-1,-1), .6, colors.HexColor("#AAB1BC")), ("VALIGN", (0,0), (-1,-1), "MIDDLE"),
        ("LEFTPADDING", (0,0), (-1,-1), 6), ("RIGHTPADDING", (0,0), (-1,-1), 6),
        ("TOPPADDING", (0,0), (-1,-1), 5), ("BOTTOMPADDING", (0,0), (-1,-1), 5)]))
    story.append(qr_block)
    doc.build(story, onFirstPage=header_footer, onLaterPages=header_footer, canvasmaker=NumberedCanvas)
    buffer.seek(0)
    return buffer


def make_pdf(row):
    """Return a flattened, permission-restricted PDF for routine sharing.

    Flattening converts each page to an image, so ordinary PDF text editing and
    selection are disabled. PDF permissions are a deterrent, not tamper-proof
    security; a recipient can still screenshot or recreate the document.
    """
    import fitz  # PyMuPDF
    from pypdf import PdfReader, PdfWriter
    from pypdf.constants import UserAccessPermissions

    source = _make_pdf_source(row)
    source_doc = fitz.open(stream=source.getvalue(), filetype="pdf")
    flattened_doc = fitz.open()
    for source_page in source_doc:
        pix = source_page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
        page = flattened_doc.new_page(width=source_page.rect.width, height=source_page.rect.height)
        page.insert_image(page.rect, pixmap=pix)
    flattened_bytes = flattened_doc.tobytes(garbage=4, deflate=True)
    source_doc.close()
    flattened_doc.close()

    reader = PdfReader(BytesIO(flattened_bytes))
    writer = PdfWriter()
    writer.append_pages_from_reader(reader)
    owner_password = os.environ.get("CHARALAMBIDES_PDF_OWNER_PASSWORD") or secrets.token_urlsafe(32)
    writer.encrypt(
        user_password="",
        owner_password=owner_password,
        permissions_flag=UserAccessPermissions.PRINT,
    )
    secured = BytesIO()
    writer.write(secured)
    secured.seek(0)
    return secured


@app.route("/verify", methods=["GET", "POST"])
@app.route("/verify/<ref_no>", methods=["GET", "POST"])
def verify_offer(ref_no=None):
    """Show a reference-entry page; verify only after the visitor submits the reference."""
    submitted = request.method == "POST"
    entered_ref = (request.form.get("ref_no") if submitted else (ref_no or request.args.get("ref", ""))).strip().upper()
    found = False
    offer = None
    # A reference embedded in a QR URL is verified immediately on page load.
    # Manual form submissions continue to work for visitors without a QR code.
    checked = bool(entered_ref)

    if checked and entered_ref:
        with get_db() as con:
            offer = con.execute(
                """SELECT ref_no, created_on, issued_at, status, full_name, passport_no,
                          date_of_birth, nationality, job_title, salary, working_hours,
                          contract_duration, joining_date, work_location, accommodation, benefits
                   FROM offers WHERE upper(ref_no)=?""",
                (entered_ref,)
            ).fetchone()
        found = offer is not None

    return render_template(
        "verify.html",
        found=found,
        checked=checked,
        ref_no=entered_ref,
        offer=offer
    ), (200 if found or not checked else 404)


@app.route("/", methods=["GET"])
def index():
    with get_db() as con:
        recent = con.execute("SELECT id, ref_no, created_on, full_name, job_title FROM offers ORDER BY id DESC LIMIT 10").fetchall()
    offer_day = cyprus_now().date()
    return render_template("index.html", recent=recent, today=offer_day.isoformat(), auto_joining_date=add_one_month(offer_day).isoformat())


@app.route("/offers/<int:offer_id>/view", methods=["GET"])
def view_offer(offer_id):
    """Open a previously generated offer PDF in the browser."""
    with get_db() as con:
        row = con.execute("SELECT * FROM offers WHERE id=?", (offer_id,)).fetchone()
    if row is None:
        abort(404)
    pdf = make_pdf(row)
    safe_name = "".join(ch for ch in row["full_name"] if ch.isalnum() or ch in (" ", "-", "_")).strip().replace(" ", "_")
    return send_file(pdf, mimetype="application/pdf", as_attachment=False,
        download_name=f"Job_Offer_{safe_name}_{row['ref_no']}.pdf")


@app.route("/offers/<int:offer_id>/delete", methods=["POST"])
def delete_offer(offer_id):
    """Delete an offer record from the app's recent-offers list/database."""
    with get_db() as con:
        cur = con.execute("DELETE FROM offers WHERE id=?", (offer_id,))
        if cur.rowcount == 0:
            abort(404)
    flash("Offer record deleted from Recently created offers. Any PDF already downloaded is not deleted.")
    return redirect(url_for("index"))


@app.route("/generate", methods=["POST"])
def generate():
    full_name = request.form.get("full_name", "").strip()
    passport_no = request.form.get("passport_no", "").strip()
    job_title = request.form.get("job_title", "").strip()
    if job_title == "Other":
        job_title = request.form.get("other_job_title", "").strip()
    salary = request.form.get("salary", "").strip()
    if not all([full_name, passport_no, job_title, salary]):
        flash("Please complete the required fields: name, passport number, job position and salary.")
        return redirect(url_for("index"))
    salary_match = re.search(r"[0-9][0-9,]*(?:\.[0-9]{1,2})?", salary)
    salary_amount = float(salary_match.group(0).replace(",", "")) if salary_match else 0
    if salary_amount < 1200:
        flash("Monthly salary must be at least €1,200 gross.")
        return redirect(url_for("index"))
    salary = format_salary(salary)
    offer_day = cyprus_now().date()
    created_on = english_date(offer_day)
    # The proposed joining date is automatically set one calendar month after the offer date.
    # It remains conditional on the required Cyprus permissions and written confirmation.
    joining_date = add_one_month(offer_day).isoformat()
    values = (created_on, full_name, passport_no, request.form.get("date_of_birth", "").strip(),
        "Pakistani", job_title, salary, "8 hours per day", "2 years",
        joining_date, "Nisou Industrial Area, 347 Lemesos Ave, 2571 Lefkosia, Cyprus",
        "Accommodation provided by the Employer and one (1) meal per day.", "€200 meal allowance per month, in addition to the agreed monthly salary.")
    with get_db() as con:
        cur = con.execute("""INSERT INTO offers
            (created_on, full_name, passport_no, date_of_birth, nationality, job_title, salary,
             working_hours, contract_duration, joining_date, work_location, accommodation, benefits, status, issued_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ISSUED', ?)""", values + (cyprus_now().isoformat(timespec="seconds"),))
        offer_id = cur.lastrowid
        # Keep a sequential 3-digit base and add a random 3-digit suffix.
        # Check the UNIQUE ref_no constraint so every issued reference is distinct.
        ref_base = offer_id % 1000
        while True:
            random_suffix = secrets.randbelow(1000)
            ref_no = f"CC-{date.today().year}-{ref_base:03d}{random_suffix:03d}"
            exists = con.execute("SELECT 1 FROM offers WHERE ref_no=?", (ref_no,)).fetchone()
            if not exists:
                break
        con.execute("UPDATE offers SET ref_no=? WHERE id=?", (ref_no, offer_id))
        row = con.execute("SELECT * FROM offers WHERE id=?", (offer_id,)).fetchone()
    pdf = make_pdf(row)
    safe_name = "".join(ch for ch in full_name if ch.isalnum() or ch in (" ", "-", "_ ")).strip().replace(" ", "_")
    return send_file(pdf, mimetype="application/pdf", as_attachment=True,
        download_name=f"Job_Offer_{safe_name}_{ref_no}.pdf")


# Initialize/migrate the database for both local execution and Gunicorn/Render imports.
init_db()

if __name__ == "__main__":
    app.run(debug=False, host="0.0.0.0", port=int(os.environ.get("PORT", "5000")))
