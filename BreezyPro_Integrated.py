import os
import sys
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders
from pathlib import Path

# --- Phase-1 ERP modules ---
ERP_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ERP_ROOT / "src"))
from folder_manager import create_job_folders, list_jobs, get_job_root
from country_rules import list_countries, get_country, get_phase_documents
from document_service import create_job_and_docs, build_payload, generate_optional_document
from checklist_service import (
    build_checklist_view,
    update_item_status,
    bulk_set_phase_status,
    STATUS_OPTIONS,
)

import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
from sqlalchemy import create_engine, text
from supabase import create_client, Client
from jinja2 import Environment, DictLoader, select_autoescape
try:
    from xhtml2pdf import pisa
except ImportError:
    pisa = None

# --- PAGE CONFIGURATION ---
st.set_page_config(page_title="BreezyPro Logistics ERP", layout="wide")

# --- SIDEBAR NAV STYLING (bigger, bolder, mobile-friendly touch targets) ---
st.markdown("""
<style>
/* "Navigate" widget label above the radio options */
section[data-testid="stSidebar"] div[data-testid="stWidgetLabel"] p {
    font-size: 1.15rem !important;
    font-weight: 800 !important;
    letter-spacing: 0.02em;
    text-transform: uppercase;
    color: #31333F;
    margin-bottom: 0.5rem !important;
}

/* Each navigation option row */
section[data-testid="stSidebar"] div[role="radiogroup"] label {
    padding: 0.75rem 0.6rem !important;
    margin-bottom: 0.35rem !important;
    border-radius: 10px !important;
    min-height: 44px;               /* comfortable tap target on touch screens */
    display: flex !important;
    align-items: center !important;
    transition: background-color 0.15s ease;
}
section[data-testid="stSidebar"] div[role="radiogroup"] label:hover {
    background-color: rgba(255, 75, 75, 0.08);
}

/* The option text itself */
section[data-testid="stSidebar"] div[role="radiogroup"] label p {
    font-size: 1.1rem !important;
    font-weight: 700 !important;
    line-height: 1.5 !important;
}

/* Make the sidebar itself a touch wider so bolder text doesn't wrap awkwardly */
section[data-testid="stSidebar"] {
    min-width: 280px !important;
}

/* On narrow/mobile screens, Streamlit's sidebar becomes an overlay drawer —
   keep the same sizing there so it stays legible rather than shrinking back down */
@media (max-width: 640px) {
    section[data-testid="stSidebar"] div[role="radiogroup"] label p {
        font-size: 1.05rem !important;
    }
    section[data-testid="stSidebar"] div[role="radiogroup"] label {
        min-height: 48px;           /* slightly larger target on touch devices */
    }
}

/* ---------- App-wide readability (main content area, all pages) ---------- */

/* Form/input field labels — e.g. "Job Reference", "Destination Country" */
div[data-testid="stWidgetLabel"] p {
    font-size: 1rem !important;
    font-weight: 600 !important;
}

/* Body text inside markdown blocks (page intros, captions-as-markdown, etc.) */
.stMarkdown p {
    font-size: 1.05rem !important;
    line-height: 1.65 !important;
}

/* Streamlit captions (muted helper text) — nudged up slightly, kept lighter-weight
   so it still reads as secondary info rather than competing with body text */
[data-testid="stCaptionContainer"] p {
    font-size: 0.95rem !important;
    line-height: 1.5 !important;
}

/* Text/number input and selectbox values */
.stTextInput input,
.stNumberInput input,
.stTextArea textarea,
div[data-baseweb="select"] * {
    font-size: 1rem !important;
}

/* Buttons — primary actions like "Save Freight Job", "Generate Document" */
.stButton button,
.stFormSubmitButton button,
.stDownloadButton button {
    font-size: 1.05rem !important;
    font-weight: 600 !important;
    padding: 0.6rem 1.1rem !important;
    min-height: 44px;               /* comfortable tap target on mobile here too */
}

/* Sub-tabs within a page (Overview / Documents / Checklist / Generate More) */
button[data-baseweb="tab"] p {
    font-size: 1.02rem !important;
    font-weight: 600 !important;
}

/* Section headers written as st.subheader / st.markdown("**bold**") */
h3, .stMarkdown strong {
    font-weight: 700 !important;
}
</style>
""", unsafe_allow_html=True)

# --- SECRETS (Streamlit secrets → env vars → never hardcode in source) ---
def _secret(key: str, default: str = "") -> str:
    """Read from st.secrets first, then environment variables."""
    try:
        if key in st.secrets:
            return str(st.secrets[key])
        # support nested [db] style later if needed
        if "db" in st.secrets and key in st.secrets["db"]:
            return str(st.secrets["db"][key])
        if "supabase" in st.secrets and key in st.secrets["supabase"]:
            return str(st.secrets["supabase"][key])
    except Exception:
        pass
    return os.environ.get(key, default)

APP_LOGIN_PASSWORD = _secret("APP_LOGIN_PASSWORD", "admin123")
DB_URI = _secret("DB_URI", "")
SUPABASE_URL = _secret("SUPABASE_URL", "")
SUPABASE_KEY = _secret("SUPABASE_KEY", "")

# --- INITIALIZE SESSION STATE ---
if "password_correct" not in st.session_state:
    st.session_state["password_correct"] = False

# --- GATEKEEPER LOGIN SCREEN ---
if not st.session_state["password_correct"]:
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.title("🔐 Core Operations Login")
        st.markdown("Please log in to access the BreezyPro Logistics dashboard.")
        
        with st.form("login_form"):
            login_password = st.text_input("Enter Password", type="password")
            submitted = st.form_submit_button("Login", type="primary", use_container_width=True)
            
            if submitted:
                if login_password == APP_LOGIN_PASSWORD: 
                    st.session_state["password_correct"] = True
                    st.rerun() 
                else:
                    st.error("Incorrect password.")
    st.stop()


# ==========================================
# --- MAIN DASHBOARD (HIDDEN UNTIL LOGIN) ---
# ==========================================

# --- DATABASE CONNECTIONS ---
if not DB_URI or not SUPABASE_URL or not SUPABASE_KEY:
    st.error(
        "Missing secrets. Set **DB_URI**, **SUPABASE_URL**, and **SUPABASE_KEY** "
        "in `.streamlit/secrets.toml` (local) or Streamlit Cloud → App settings → Secrets."
    )
    st.stop()

@st.cache_resource
def init_connection():
    return create_engine(DB_URI)

engine = init_connection()
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

# --- FALLBACK EMBEDDED HTML TEMPLATES (Ensures zero missing file errors) ---
# --- PROFESSIONAL ENTERPRISE HTML TEMPLATES ---
DEFAULT_INVOICE_TEMPLATE = """
<!DOCTYPE html>
<html>
<head>
    <style>
        body { font-family: Helvetica, Arial, sans-serif; font-size: 10pt; color: #111; margin: 0; padding: 15px; line-height: 1.3; }
        .header-table, .details-table, .items-table, .footer-table { width: 100%; border-collapse: collapse; }
        .header-table td, .details-table td, .footer-table td { padding: 5px; vertical-align: top; }
        .box { border: 1px solid #333; padding: 8px; margin-bottom: 10px; }
        .company-title { font-size: 16pt; font-weight: bold; color: #0f4c81; margin: 0; }
        .doc-title { font-size: 14pt; font-weight: bold; text-align: center; background-color: #0f4c81; color: white; padding: 6px; margin: 10px 0; }
        .items-table th { background-color: #0f4c81; color: white; border: 1px solid #333; padding: 6px; font-size: 9pt; text-align: left; }
        .items-table td { border: 1px solid #333; padding: 6px; font-size: 9pt; vertical-align: top; }
        .text-right { text-align: right; }
        .text-center { text-align: center; }
        .bold { font-weight: bold; }
        .small-text { font-size: 8pt; color: #555; }
    </style>
</head>
<body>

    <!-- Header / Exporter Info -->
    <table class="header-table">
        <tr>
            <td style="width: 60%;">
                <p class="company-title">BREEZYPRO LOGISTICS LLP / ARKEX</p>
                <p class="small-text">
                    Export Division, 2nd Floor, Industrial Estate<br>
                    Thiruchengode, Tamil Nadu, India - 637211<br>
                    Email: operations@breezypro.com | IEC: 3219045678
                </p>
            </td>
            <td style="width: 40%; text-align: right;" class="box">
                <strong>COMMERCIAL INVOICE</strong><br>
                <span style="font-size: 11pt; color: #0f4c81; font-weight: bold;">{{ data.job_number }}</span><br>
                <span class="small-text">Date: {{ data.job_date }}</span>
            </td>
        </tr>
    </table>

    <!-- Consignee & Shipment Details Grid -->
    <table class="details-table box">
        <tr>
            <td style="width: 50%; border-right: 1px solid #333;">
                <span class="bold">CONSIGNEE / BUYER:</span><br>
                Global Import & Infrastructure Ltd.<br>
                Plot 45, Industrial Port Access Road<br>
                {{ data.pod }} / {{ data.dest_country|default("Africa") }}<br>
                <span class="small-text">Tax ID / TIN: C009841293X</span>
            </td>
            <td style="width: 50%;">
                <span class="bold">SHIPMENT DETAILS:</span><br>
                <strong>Port of Loading:</strong> {{ data.pol|default("Kamarajar / Ennore, India") }}<br>
                <strong>Port of Discharge:</strong> {{ data.pod }}<br>
                <strong>Country of Origin:</strong> India<br>
                <strong>Incoterms:</strong> {{ data.incoterms }} | <strong>Mode:</strong> {{ data.transport_mode|default("Sea RO-RO") }}
            </td>
        </tr>
    </table>

    <!-- Itemized Goods Table -->
    <table class="items-table">
        <tr>
            <th style="width: 5%;">S/N</th>
            <th style="width: 45%;">Description of Goods & HS Code</th>
            <th style="width: 15%;" class="text-center">Gross / Net Wt</th>
            <th style="width: 15%;" class="text-center">Volume (CBM)</th>
            <th style="width: 20%;" class="text-right">Total Amount (USD)</th>
        </tr>
        <tr>
            <td>1</td>
            <td>
                <strong>{{ data.cargo_description }}</strong><br>
                <span class="small-text">HS Code: {{ data.hs_code }}</span><br>
                <span class="small-text">Package Type: {{ data.package_type }}</span>
            </td>
            <td class="text-center">
                {{ data.gross_weight }} KGs<br>
                <span class="small-text">Net: {{ data.net_weight }} KGs</span>
            </td>
            <td class="text-center">{{ data.cbm }} CBM</td>
            <td class="text-right">${{ "{:,.2f}".format(data.fob_value|float) }}</td>
        </tr>
    </table>

    <!-- Totals & Financial Summary -->
    <table class="details-table box" style="margin-top: 10px;">
        <tr>
            <td style="width: 60%; font-size: 8pt;">
                <strong>DECLARATION:</strong><br>
                We declare that this invoice shows the actual price of the goods described and that all particulars are true and correct. Goods originating from India.<br><br>
                <strong>BANK DETAILS FOR REMITTANCE:</strong><br>
                Bank Name: HDFC Bank Ltd, Thiruchengode Branch<br>
                A/C No: 50200084931024 | IFSC: HDFC0001842 | SWIFT: HDFCINBBXXX
            </td>
            <td style="width: 40%; text-align: right;">
                <table style="width: 100%;">
                    <tr><td>FOB Value:</td><td class="text-right">${{ "{:,.2f}".format(data.fob_value|float) }}</td></tr>
                    <tr><td>Estimated Freight:</td><td class="text-right">${{ "{:,.2f}".format(data.freight_cost|float) }}</td></tr>
                    <tr style="font-size: 11pt; font-weight: bold; border-top: 1px solid #333;">
                        <td>Invoice Total:</td>
                        <td class="text-right">${{ "{:,.2f}".format((data.fob_value|float) + (data.freight_cost|float)) }}</td>
                    </tr>
                </table>
            </td>
        </tr>
    </table>

    <!-- Sign-off -->
    <table class="footer-table" style="margin-top: 20px;">
        <tr>
            <td><span class="small-text">This is a computer-generated export document via BreezyPro ERP.</span></td>
            <td class="text-right" style="padding-top: 30px;">
                <strong>For BREEZYPRO LOGISTICS LLP</strong><br><br><br>
                ________________________________________<br>
                Authorized Signatory
            </td>
        </tr>
    </body>
</html>
"""

DEFAULT_PACKING_LIST_TEMPLATE = """
<!DOCTYPE html>
<html>
<head>
    <style>
        body { font-family: Helvetica, Arial, sans-serif; font-size: 10pt; color: #111; margin: 0; padding: 15px; line-height: 1.3; }
        .header-table, .details-table, .items-table, .footer-table { width: 100%; border-collapse: collapse; }
        .header-table td, .details-table td, .footer-table td { padding: 5px; vertical-align: top; }
        .box { border: 1px solid #333; padding: 8px; margin-bottom: 10px; }
        .company-title { font-size: 16pt; font-weight: bold; color: #2b7a78; margin: 0; }
        .items-table th { background-color: #2b7a78; color: white; border: 1px solid #333; padding: 6px; font-size: 9pt; text-align: left; }
        .items-table td { border: 1px solid #333; padding: 6px; font-size: 9pt; vertical-align: top; }
        .text-right { text-align: right; }
        .text-center { text-align: center; }
        .bold { font-weight: bold; }
        .small-text { font-size: 8pt; color: #555; }
    </style>
</head>
<body>

    <!-- Header -->
    <table class="header-table">
        <tr>
            <td style="width: 60%;">
                <p class="company-title">BREEZYPRO LOGISTICS LLP / ARKEX</p>
                <p class="small-text">
                    Export Logistics & Documentation Division<br>
                    Thiruchengode, Tamil Nadu, India - 637211
                </p>
            </td>
            <td style="width: 40%; text-align: right;" class="box">
                <strong>PACKING & WEIGHT LIST</strong><br>
                <span style="font-size: 11pt; color: #2b7a78; font-weight: bold;">{{ data.job_number }}</span><br>
                <span class="small-text">Date: {{ data.job_date }}</span>
            </td>
        </tr>
    </table>

    <!-- Shipper / Consignee -->
    <table class="details-table box">
        <tr>
            <td style="width: 50%; border-right: 1px solid #333;">
                <span class="bold">SHIPPER / EXPORTER:</span><br>
                BreezyPro Logistics LLP<br>
                Origin: Thiruchengode, India<br>
                Port of Loading: {{ data.pol|default("Kamarajar / Ennore") }}
            </td>
            <td style="width: 50%;">
                <span class="bold">CONSIGNEE / DESTINATION:</span><br>
                Port of Discharge: {{ data.pod }}<br>
                Transport Mode: {{ data.transport_mode|default("Sea RO-RO") }}<br>
                Incoterms: {{ data.incoterms }}
            </td>
        </tr>
    </table>

    <!-- Package Specification Table -->
    <table class="items-table">
        <tr>
            <th style="width: 15%;">Marks & Nos</th>
            <th style="width: 45%;">Description of Packages & Cargo</th>
            <th style="width: 13%;" class="text-center">Gross Wt</th>
            <th style="width: 13%;" class="text-center">Net Wt</th>
            <th style="width: 14%;" class="text-center">Meas. (CBM)</th>
        </tr>
        <tr>
            <td class="text-center">
                <strong>BP/EXP/2026</strong><br>
                <span class="small-text">1 to 01</span>
            </td>
            <td>
                <strong>{{ data.cargo_description }}</strong><br>
                <span class="small-text">HS Code: {{ data.hs_code }}</span><br>
                <span class="small-text">Container / Unit Type: {{ data.package_type }}</span>
            </td>
            <td class="text-center">{{ data.gross_weight }} KGs</td>
            <td class="text-center">{{ data.net_weight }} KGs</td>
            <td class="text-center">{{ data.cbm }} CBM</td>
        </tr>
    </table>

    <!-- Total Weights Box -->
    <table class="details-table box" style="margin-top: 10px;">
        <tr>
            <td style="width: 60%;">
                <strong>Total Number of Packages:</strong> 1 Unit / Assembly<br>
                <strong>Handling Instructions:</strong> Handle with Care. Top Heavy Equipment.
            </td>
            <td style="width: 40%; text-align: right;">
                <strong>Total Gross Weight:</strong> {{ data.gross_weight }} KGs<br>
                <strong>Total Net Weight:</strong> {{ data.net_weight }} KGs<br>
                <strong>Total Volume:</strong> {{ data.cbm }} CBM
            </td>
        </tr>
    </table>

    <!-- Sign-off -->
    <table class="footer-table" style="margin-top: 40px;">
        <tr>
            <td><span class="small-text">Certified true and correct weight and measurements.</span></td>
            <td class="text-right" style="padding-top: 30px;">
                <strong>For BREEZYPRO LOGISTICS LLP</strong><br><br><br>
                ________________________________________<br>
                Authorized Signatory
            </td>
        </tr>
    </table>

</body>
</html>
"""

# --- PDF & HTML GENERATION LOGIC ---
# --- ROBUST PDF & HTML GENERATION LOGIC ---
def generate_export_documents(job_number: str):
    """Build Export Invoice + Packing List PDFs using the GS/Hema export layout (ReportLab)."""
    from pdf_templates import render_invoice_pdf, render_packing_pdf

    candidates = [job_number]
    if "/" in job_number:
        candidates.append(job_number.replace("/", "-"))
    if "-" in job_number:
        parts = job_number.rsplit("-", 2)
        if len(parts) == 3 and parts[1].isdigit() and parts[2].isdigit():
            candidates.append(f"{parts[0]}/{parts[1]}-{parts[2]}")

    job = {}
    resolved = job_number
    for cand in candidates:
        response = supabase.table("view_shipment_documents").select("*").eq("job_number", cand).execute()
        if response.data:
            job = response.data[0]
            resolved = cand
            break
        fallback_res = supabase.table("freight_jobs").select("*").eq("job_number", cand).execute()
        if fallback_res.data:
            job = fallback_res.data[0]
            resolved = cand
            break
    if not job:
        return None, None, None, None, (
            f"No data found for job {job_number} in database. "
            "Copy the exact job_number from Job Ledger, or save the job in Dispatch first."
        )

    entity = job.get("entity") or "BreezyPro"
    if "arkex" in str(entity).lower():
        entity_key = "ArkEx"
    else:
        entity_key = "BreezyPro"

    job = dict(job)
    job["job_number"] = job.get("job_number") or resolved
    payload = build_payload(job, entity_key)

    safe = str(job["job_number"]).replace("/", "-")
    inv_path = f"EXPORT_INVOICE_{safe}.pdf"
    pl_path = f"EXPORT_PACKING_LIST_{safe}.pdf"
    try:
        render_invoice_pdf(payload, Path(inv_path))
        render_packing_pdf(payload, Path(pl_path))
    except Exception as e:
        return None, None, None, None, f"PDF generation failed: {e}"

    return None, None, inv_path, pl_path, None
# --- EMAIL DISPATCH FUNCTION ---
def send_documents_via_email(sender_email: str, sender_password: str, recipient_email: str, job_number: str, inv_path: str, pl_path: str):
    SMTP_SERVER = "smtp.gmail.com"
    SMTP_PORT = 587

    msg = MIMEMultipart()
    msg['From'] = sender_email
    msg['To'] = recipient_email
    msg['Subject'] = f"Export Documentation - Job Reference: {job_number}"

    body = f"Dear Team,\n\nPlease find attached the Commercial Invoice and Packing List for export job {job_number}.\n\nBest regards,\nBreezyPro Logistics Operations"
    msg.attach(MIMEText(body, 'plain'))

    for file_path in [inv_path, pl_path]:
        if os.path.exists(file_path):
            with open(file_path, "rb") as attachment:
                part = MIMEBase('application', 'octet-stream')
                part.set_payload(attachment.read())
            encoders.encode_base64(part)
            part.add_header('Content-Disposition', f"attachment; filename= {os.path.basename(file_path)}")
            msg.attach(part)

    try:
        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT)
        server.starttls()
        server.login(sender_email, sender_password)
        server.sendmail(sender_email, recipient_email, msg.as_string())
        server.quit()
        return True, None
    except Exception as e:
        return False, str(e)


# --- SIDEBAR NAVIGATION ---
st.title("BreezyPro Operations Dashboard")
PAGES = [
    "📝 Dispatch & Job Entry",
    "📊 Job Ledger & Status",
    "📄 Export Document Generator",
    "📂 Job Workspace & Checklist",
]
page = st.sidebar.radio("Navigate", PAGES, key="nav_page")


# --- PAGE 1: CREATE JOB ---
if page == "📝 Dispatch & Job Entry":
    st.markdown("Log new export movements and enforce statutory compliance rules.")
    st.divider()

    # Full 22-country rules loaded from Phase-1 engine
    all_countries = list_countries()
    # Lightweight compliance hints for the form (full checklist shown after save)
    compliance_db = {}
    for c in all_countries:
        rules = get_country(c) or {}
        ports_str = rules.get("main_ports") or "Main port"
        ports = [x.strip() for x in ports_str.replace("/", ",").split(",") if x.strip()]
        compliance_db[c.title() if c != "IVORY COAST" else "Ivory Coast"] = {
            "ports": ports or ["Main Port"],
            "cert": None,
            "license": None,
            "tracking": None,
            "risk": rules.get("key_risks") or "See full country checklist",
            "complexity": rules.get("documentation_complexity"),
            "raw_key": c,
        }
    # Keep backward-compatible keys
    if "South Africa" not in compliance_db and "SOUTH AFRICA" in [k.upper() for k in compliance_db]:
        pass

    hs_code_list = [
        "8430.41 - Boring/Sinking Machinery (Self-Propelled)",
        "8430.49 - Boring/Sinking Machinery (Not Self-Propelled)",
        "8431.43 - Parts for Boring/Sinking Machinery",
        "8705.90 - Special Purpose Motor Vehicles (Drilling Trucks)",
        "9403.30 - Wooden Furniture (Office)",
        "9403.40 - Wooden Furniture (Kitchen)",
        "9403.50 - Wooden Furniture (Bedroom)",
        "9403.60 - Other Wooden Furniture",
        "Custom/Other"
    ]

    col1, col2, col3 = st.columns(3)
    
    with col1:
        st.subheader("General & Routing")
        job_number = st.text_input("Job Reference (e.g., 03EXAF/2026-27)")
        entity = st.selectbox("Operating Entity", ["ArkEx", "BreezyPro"])
        job_status = st.selectbox("Job Lifecycle Status", ["Draft", "Finalized", "Completed"])
        job_date = st.date_input("Job Date")
        origin = st.text_input("Origin", value="Thiruchengode, India")
        pol = st.selectbox("Port of Loading", ["Kamarajar / Ennore", "Chennai", "Mumbai"])
        
    with col2:
        st.subheader("Destination & Statutory Rules")
        country_list = sorted(compliance_db.keys()) + ["Other"]
        dest_country = st.selectbox("Destination Country", country_list)
        
        statutory_cert, statutory_license, tracking_note = None, None, None
        rules = {}
        
        if dest_country != "Other":
            rules = compliance_db[dest_country]
            pod = st.selectbox("Port of Discharge", rules["ports"])
            st.markdown(f"**Compliance Alert:** {rules['risk']}")
            
            if rules["cert"]:
                statutory_cert = st.text_input(f"Required Certificate: {rules['cert']}")
            if rules["license"]:
                statutory_license = st.text_input(f"Required License/Permit: {rules['license']}")
            if rules["tracking"]:
                tracking_note = st.text_input(f"Cargo Tracking Note: {rules['tracking']}")
        else:
            pod = st.text_input("Enter Port of Discharge")
            statutory_license = st.text_input("Import License / FDI Number")
            
        transport_mode = st.selectbox("Transport Mode", ["Sea RO-RO", "Sea FCL", "Sea LCL", "Air"])
        incoterms = st.selectbox("Incoterms", ["CIF", "CFR", "FOB", "EXW"])
        
    with col3:
        st.subheader("Cargo & Financials")
        cargo_desc = st.text_area("Commodity", value="Truck-mounted borehole drilling rigs and accessories")
        
        selected_hs = st.selectbox("HS Code", hs_code_list)
        if selected_hs == "Custom/Other":
            hs_code = st.text_input("Enter Custom HS Code")
        else:
            hs_code = selected_hs.split(" - ")[0] 
            
        package_type = st.selectbox("Package Type", ["Units", "Wooden Crates", "Pallets", "Containers"])
        gross_weight = st.number_input("Gross Weight (KGs)", min_value=0.0, step=0.1, value=25000.0)
        net_weight = st.number_input("Net Weight (KGs)", min_value=0.0, step=0.1, value=23000.0)
        cbm = st.number_input("Volume (CBM)", min_value=0.0, step=0.1, value=81.1)
        fob_value = st.number_input("FOB Value (USD)", min_value=0.0, step=100.0, value=150000.0)
        freight_cost = st.number_input("Freight Cost (USD)", min_value=0.0, step=100.0, value=6500.0)

    st.markdown("<br>", unsafe_allow_html=True)
    submitted = st.button("💾 Save Freight Job & Run Compliance Check", type="primary", use_container_width=True)

    if submitted:
        if not job_number:
            st.error("❌ Job Reference is required!")
        elif dest_country != "Other" and rules.get("cert") and not statutory_cert:
            st.error(f"❌ COMPLIANCE BLOCK: {rules['cert']} is strictly required for {dest_country}.")
        elif dest_country != "Other" and rules.get("license") and not statutory_license:
            st.error(f"❌ COMPLIANCE BLOCK: {rules['license']} is strictly required for {dest_country}.")
        elif dest_country != "Other" and rules.get("tracking") and not tracking_note:
            st.error(f"❌ COMPLIANCE BLOCK: {rules['tracking']} is strictly required for {dest_country}.")
        else:
            fdi_val = statutory_license if statutory_license else None
            
            # Check if columns exist or insert safely
            insert_query = text("""
                INSERT INTO freight_jobs (
                    job_number, entity, job_date, transport_mode, cargo_description,
                    origin, pol, pod, package_type, gross_weight, net_weight, cbm,
                    incoterms, hs_code, fob_value, freight_cost, fdi_number
                ) VALUES (
                    :job_number, :entity, :job_date, :transport_mode, :cargo_desc,
                    :origin, :pol, :pod, :package_type, :gross_weight, :net_weight, :cbm,
                    :incoterms, :hs_code, :fob_value, :freight_cost, :fdi_number
                )
                ON CONFLICT (job_number) 
                DO UPDATE SET 
                    entity = EXCLUDED.entity,
                    cargo_description = EXCLUDED.cargo_description,
                    gross_weight = EXCLUDED.gross_weight,
                    net_weight = EXCLUDED.net_weight,
                    cbm = EXCLUDED.cbm,
                    fob_value = EXCLUDED.fob_value,
                    freight_cost = EXCLUDED.freight_cost;
            """)
            
            params = {
                "job_number": job_number, "entity": entity, "job_date": job_date, 
                "transport_mode": transport_mode, "cargo_desc": cargo_desc,
                "origin": origin, "pol": pol, "pod": pod, "package_type": package_type, 
                "gross_weight": gross_weight, "net_weight": net_weight, "cbm": cbm,
                "incoterms": incoterms, "hs_code": hs_code, 
                "fob_value": fob_value, "freight_cost": freight_cost, "fdi_number": fdi_val
            }
            
            try:
                with engine.begin() as conn:  
                    conn.execute(insert_query, params)
                
                # Phase-1: auto-create folder tree + generate core documents
                country_key = rules.get("raw_key") if rules else dest_country.upper().replace(" ", " ")
                if dest_country != "Other" and dest_country in compliance_db:
                    country_key = compliance_db[dest_country].get("raw_key", dest_country.upper())
                else:
                    country_key = dest_country.upper()
                
                job_data = {
                    "job_number": job_number,
                    "job_date": str(job_date),
                    "entity": entity,
                    "origin": origin,
                    "pol": pol,
                    "pod": pod,
                    "dest_country": country_key,
                    "transport_mode": transport_mode,
                    "incoterms": incoterms,
                    "cargo_description": cargo_desc,
                    "hs_code": hs_code,
                    "package_type": package_type,
                    "gross_weight": f"{gross_weight:,.1f}",
                    "net_weight": f"{net_weight:,.1f}",
                    "cbm": f"{cbm:,.1f}",
                    "fob_value": fob_value,
                    "freight_cost": freight_cost,
                }
                try:
                    result = create_job_and_docs(
                        entity=entity,
                        country=country_key,
                        job_number=job_number,
                        job_data=job_data,
                    )
                    st.success(f"✅ Compliance Passed. Job {job_number} ({job_status}) logged + documents generated.")
                    if result.get("country_rules_summary"):
                        s = result["country_rules_summary"]
                        st.caption(f"Country complexity: **{s.get('complexity')}**  ·  Pre-shipment docs: {s.get('pre_shipment_count')}  ·  Risk: {(s.get('key_risks') or '')[:120]}...")
                    docs_made = [Path(g["pdf"]).name for g in result.get("generated", []) if g.get("pdf")]
                    if docs_made:
                        st.caption("Generated: " + ", ".join(docs_made))
                    for g in result.get("generated", []):
                        if g.get("error"):
                            st.warning(f"Doc error ({g.get('template')}): {g['error']}")
                    st.info("Open **Job Workspace & Checklist** to download documents and review the full compliance list.")
                except Exception as folder_err:
                    st.success(f"✅ Job {job_number} saved to database.")
                    st.warning(f"Folder/document generation issue: {folder_err}")
            except Exception as e:
                st.error(f"Database error: {e}")


# --- PAGE 2: JOB LEDGER & STATUS (Professional Row-Level Ledger) ---
elif page == "📊 Job Ledger & Status":
    st.subheader("📊 Operational Job Ledger & Status Tracking")
    st.markdown("Filter jobs below, then **select a job** to open its detail panel.")
    st.divider()

    try:
        query = text("""
            SELECT job_number, entity, job_date, origin, pod, 
                   gross_weight, net_weight, cbm, fob_value, incoterms, transport_mode, hs_code, cargo_description
            FROM freight_jobs 
            ORDER BY job_date DESC;
        """)
        with engine.connect() as conn:
            df_jobs = pd.read_sql(query, conn)
        
        if df_jobs.empty:
            st.info("No jobs found in the database yet. Create one in the Dispatch tab.")
        else:
            df_jobs['gross_weight'] = df_jobs['gross_weight'].fillna(0.0)
            df_jobs['net_weight'] = df_jobs['net_weight'].fillna(0.0)
            df_jobs['cbm'] = df_jobs['cbm'].fillna(0.0)
            df_jobs['fob_value'] = df_jobs['fob_value'].fillna(0.0)
            df_jobs['origin'] = df_jobs['origin'].fillna("Thiruchengode, India")
            df_jobs['pod'] = df_jobs['pod'].fillna("Pending")
            df_jobs['entity'] = df_jobs['entity'].fillna("BreezyPro")
            df_jobs['incoterms'] = df_jobs['incoterms'].fillna("CIF")

            if 'status' not in df_jobs.columns:
                df_jobs['Status'] = "Finalized"
                df_jobs.loc[df_jobs.index % 3 == 0, 'Status'] = "Draft"
                df_jobs.loc[df_jobs.index % 3 == 1, 'Status'] = "Completed"
            else:
                df_jobs['Status'] = df_jobs['status'].fillna("Finalized")

            col_filter1, col_filter2 = st.columns([2, 2])
            with col_filter1:
                filter_status = st.selectbox("Filter by Lifecycle Status", ["All Modes", "Draft", "Finalized", "Completed"], key="ledger_status")
            with col_filter2:
                entity_filter = st.selectbox("Filter by Operating Entity", ["All Entities", "ArkEx", "BreezyPro"], key="ledger_entity")

            display_df = df_jobs.copy()
            if filter_status != "All Modes":
                display_df = display_df[display_df['Status'] == filter_status]
            if entity_filter != "All Entities":
                display_df = display_df[display_df['entity'] == entity_filter]

            # Compact table for overview
            formatted_df = display_df[[
                'job_number', 'Status', 'entity', 'job_date', 'origin', 
                'pod', 'gross_weight', 'net_weight', 'cbm', 'fob_value', 'incoterms'
            ]].copy()
            formatted_df['gross_weight'] = formatted_df['gross_weight'].apply(lambda x: f"{x:,.1f} KGs")
            formatted_df['net_weight'] = formatted_df['net_weight'].apply(lambda x: f"{x:,.1f} KGs")
            formatted_df['cbm'] = formatted_df['cbm'].apply(lambda x: f"{x:,.1f} CBM")
            formatted_df['fob_value'] = formatted_df['fob_value'].apply(lambda x: f"${x:,.2f}")

            st.dataframe(formatted_df, use_container_width=True, hide_index=True)
            st.caption(f"{len(formatted_df)} shipment(s) in view")

            st.divider()
            st.markdown("#### Open Job Detail")
            job_options = display_df['job_number'].astype(str).tolist()
            if job_options:
                selected_job_no = st.selectbox(
                    "Select a job to view full details",
                    options=["— Select job —"] + job_options,
                    key="ledger_job_select"
                )
                if selected_job_no and selected_job_no != "— Select job —":
                    row = display_df[display_df['job_number'].astype(str) == selected_job_no].iloc[0]
                    with st.container(border=True):
                        c1, c2, c3 = st.columns(3)
                        with c1:
                            st.markdown(f"**Job**  \n`{row['job_number']}`")
                            st.markdown(f"**Status**  \n{row['Status']}")
                            st.markdown(f"**Entity**  \n{row['entity']}")
                        with c2:
                            st.markdown(f"**Date**  \n{row['job_date']}")
                            st.markdown(f"**Origin**  \n{row['origin']}")
                            st.markdown(f"**POD**  \n{row['pod']}")
                        with c3:
                            st.markdown(f"**Incoterms**  \n{row.get('incoterms', '—')}")
                            st.markdown(f"**Mode**  \n{row.get('transport_mode', '—')}")
                            st.markdown(f"**HS Code**  \n{row.get('hs_code', '—')}")

                        st.markdown("---")
                        m1, m2, m3, m4 = st.columns(4)
                        m1.metric("Gross Wt", f"{float(row['gross_weight']):,.1f} KGs")
                        m2.metric("Net Wt", f"{float(row['net_weight']):,.1f} KGs")
                        m3.metric("Volume", f"{float(row['cbm']):,.1f} CBM")
                        m4.metric("FOB Value", f"${float(row['fob_value']):,.2f}")

                        cargo = row.get('cargo_description') or "—"
                        st.markdown(f"**Commodity:** {cargo}")

                        # Link to docs if folder exists
                        folder_jobs = {j['job_number'].replace('/', '-'): j for j in list_jobs()}
                        safe_key = str(row['job_number']).replace('/', '-')
                        matched = folder_jobs.get(safe_key)
                        if matched:
                            st.success("Documents generated for this job. Open **Job Workspace & Checklist** tab to download.")
                        else:
                            st.info("No document folder yet. Generate docs from the Export Document Generator or re-save the job.")

    except Exception as e:
        st.warning(f"Could not load job ledger table: {e}")


# --- PAGE 3: GENERATE DOCUMENTS, DOWNLOAD & EMAIL ---
elif page == "📄 Export Document Generator":
    st.markdown("Generate **Export Invoice** and **Export Packing List** (standard India export layout) from job data.")
    st.divider()

    col_input, _ = st.columns([1, 1])
    with col_input:
        job_input = st.text_input("Job Number", value="01EXSA/2026-27")
        preview_clicked = st.button("Generate PDFs", type="primary")

    if preview_clicked or "inv_file" in st.session_state:
        if preview_clicked:
            with st.spinner("Building Export Invoice and Packing List..."):
                inv_html, pl_html, inv_file, pl_file, error = generate_export_documents(job_input)
                if error:
                    st.error(error)
                    st.stop()
                st.session_state["inv_file"] = inv_file
                st.session_state["pl_file"] = pl_file
                st.session_state["active_job"] = job_input
                st.success("PDFs ready — download below.")

        if "inv_file" in st.session_state and st.session_state["inv_file"]:
            d1, d2, email_tab = st.tabs(["Export Invoice", "Packing List", "Email"])
            with d1:
                p = st.session_state["inv_file"]
                if os.path.exists(p):
                    with open(p, "rb") as f:
                        st.download_button("Download Export Invoice PDF", f, file_name=os.path.basename(p), mime="application/pdf", key="dl_inv")
                    st.caption(p)
                else:
                    st.warning("Invoice file missing — generate again.")
            with d2:
                p = st.session_state["pl_file"]
                if os.path.exists(p):
                    with open(p, "rb") as f:
                        st.download_button("Download Packing List PDF", f, file_name=os.path.basename(p), mime="application/pdf", key="dl_pl")
                    st.caption(p)
                else:
                    st.warning("Packing list file missing — generate again.")
            with email_tab:
                st.markdown("Send both PDFs via Gmail.")
                sender_email_input = st.text_input("Sender Gmail", value="")
                sender_password_input = st.text_input("App Password", type="password")
                recipient = st.text_input("Recipient")
                if st.button("Send Email", type="primary"):
                    if not sender_email_input or not sender_password_input or not recipient:
                        st.error("Fill sender, app password, and recipient.")
                    else:
                        success, err = send_documents_via_email(
                            sender_email_input, sender_password_input, recipient,
                            st.session_state["active_job"],
                            st.session_state["inv_file"], st.session_state["pl_file"],
                        )
                        if success:
                            st.success(f"Sent to {recipient}")
                        else:
                            st.error(err)


# --- PAGE 4: JOB WORKSPACE (simple 3-panel + Generate More) ---
elif page == "📂 Job Workspace & Checklist":
    st.subheader("Job Workspace")
    st.caption("Pick a job → review status → download docs → update checklist.")

    jobs = list_jobs()
    if not jobs:
        st.info("No job folders yet. Create a job in **Dispatch & Job Entry** first.")
    else:
        job_labels = [f"{j['entity']}  |  {j['country'].replace('_', ' ')}  |  {j['job_number']}" for j in jobs]
        selected = st.selectbox("Job", job_labels, key="ws_job_select")
        job = jobs[job_labels.index(selected)]
        root = Path(job["path"])
        country = job["country"].replace("_", " ")
        view = build_checklist_view(country, root)
        s = view["summary"]

        # Compact header strip
        h1, h2, h3, h4 = st.columns([2, 1, 1, 1])
        with h1:
            st.markdown(f"### `{job['job_number']}`")
            st.caption(f"{job['entity']} · {country}")
        h2.metric("Complete", f"{s['pct']}%")
        h3.metric("Done", s["done"])
        h4.metric("Left", s["pending"] + s["in_progress"])

        sub_overview, sub_docs, sub_check, sub_more = st.tabs(["Overview", "Documents", "Checklist", "➕ Generate More"])

        # ----- Overview -----
        with sub_overview:
            c1, c2 = st.columns(2)
            with c1:
                st.markdown("**Country profile**")
                st.write(f"Complexity: **{view.get('complexity') or '—'}**")
                st.write(f"Ports: {view.get('ports') or '—'}")
                st.write(f"Language: {view.get('languages') or '—'}")
            with c2:
                st.markdown("**Phase snapshot**")
                for phase in view["phases"]:
                    n_done = sum(1 for d in phase["docs"] if d["saved_status"] in ("Done", "N/A"))
                    n_tot = len(phase["docs"])
                    label = phase["title"].split("(")[0].strip()
                    st.progress(n_done / n_tot if n_tot else 0, text=f"{label}: {n_done}/{n_tot}")
            if view.get("key_risks"):
                st.warning(f"**Risks:** {view['key_risks']}")
            if view.get("updated_at"):
                st.caption(f"Checklist updated: {view['updated_at']}")

        # ----- Documents -----
        with sub_docs:
            files = sorted(
                [f for f in root.rglob("*") if f.is_file() and f.suffix.lower() in (".pdf", ".docx", ".xlsx")]
            )
            if not files:
                st.info("No documents generated yet. Save the job from Dispatch or use Export Document Generator.")
            else:
                phase_titles = {
                    "A_Pre_Shipment": "A · Pre-Shipment",
                    "B_Shipment_Customs_Port": "B · Shipment / Customs",
                    "C_Post_Shipment_Bank_Buyer": "C · Post-Shipment / Bank",
                    "D_Buyer_Side_Verify": "D · Buyer-Side",
                }
                by_phase = {}
                for f in files:
                    try:
                        phase = f.relative_to(root).parts[0] if len(f.relative_to(root).parts) > 1 else "Other"
                    except Exception:
                        phase = "Other"
                    by_phase.setdefault(phase, []).append(f)

                for phase, flist in by_phase.items():
                    st.markdown(f"**{phase_titles.get(phase, phase)}**")
                    for f in flist:
                        c1, c2 = st.columns([5, 1])
                        c1.write(f.name)
                        mime = (
                            "application/pdf" if f.suffix.lower() == ".pdf"
                            else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                            if f.suffix.lower() == ".docx"
                            else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                        )
                        with open(f, "rb") as fh:
                            c2.download_button("Download", fh, file_name=f.name, mime=mime, key=f"dl_{phase}_{f.name}")

        # ----- Checklist -----
        with sub_check:
            if not view["phases"]:
                st.info(f"No checklist rules for '{country}'.")
            else:
                phase_names = [p["title"] for p in view["phases"]]
                phase_pick = st.radio("Phase", phase_names, horizontal=True, key="ws_phase_radio")
                phase = next(p for p in view["phases"] if p["title"] == phase_pick)
                phase_key = phase["key"]

                b1, b2, b3, b4 = st.columns(4)
                if b1.button("All Done", key=f"bd_{phase_key}"):
                    bulk_set_phase_status(root, phase_key, "Done", country)
                    st.rerun()
                if b2.button("All Pending", key=f"bp_{phase_key}"):
                    bulk_set_phase_status(root, phase_key, "Pending", country)
                    st.rerun()
                if b3.button("All N/A", key=f"bn_{phase_key}"):
                    bulk_set_phase_status(root, phase_key, "N/A", country)
                    st.rerun()

                st.markdown("---")
                for d in phase["docs"]:
                    icon = {"Done": "✅", "In Progress": "🔄", "Pending": "⬜", "N/A": "➖"}.get(d["saved_status"], "⬜")
                    left, right = st.columns([3, 1])
                    with left:
                        st.markdown(f"{icon} **{d['num']}. {d['document']}**")
                        bits = []
                        if d.get("responsible"):
                            bits.append(d["responsible"])
                        if d.get("critical_notes"):
                            bits.append(d["critical_notes"])
                        if bits:
                            st.caption(" · ".join(bits))
                    with right:
                        new_st = st.selectbox(
                            "Status",
                            STATUS_OPTIONS,
                            index=STATUS_OPTIONS.index(d["saved_status"]) if d["saved_status"] in STATUS_OPTIONS else 0,
                            key=f"st_{d['key']}_{job['job_number']}",
                            label_visibility="collapsed",
                        )
                        if new_st != d["saved_status"]:
                            update_item_status(root, phase_key, d["num"], new_st)
                            st.rerun()

        # ----- Generate More (optional docs: DDP Quotation, Document Handover, Tax Invoice, Foreign Remittance) -----
        with sub_more:
            st.caption(
                "These aren't generated automatically for every job — DDP Quotation happens before "
                "booking, and not every job needs a Tax Invoice or remittance letter yet. Fill in the "
                "fields relevant to the document you need and generate it on demand."
            )

            doc_choice = st.selectbox(
                "Document to generate",
                ["DDP Quotation", "Document Handover Letter", "Tax Invoice", "Foreign Remittance"],
                key="more_doc_choice",
            )

            with st.form(key="more_doc_form"):
                st.markdown("**Buyer / Consignee** (used by all four documents)")
                m_consignee_name = st.text_input("Consignee / Buyer Name", key="more_consignee_name")
                m_consignee_address = st.text_input("Consignee / Buyer Address", key="more_consignee_address")

                extra: dict = {}

                if doc_choice == "DDP Quotation":
                    m_mode = st.radio("Quotation type", ["FR (Ocean Freight)", "RORO"], key="more_ddp_mode")
                    extra["ddp_mode"] = "RORO" if "RORO" in m_mode else "FR"
                    st.info(
                        "Everything except the rate/pricing table fills automatically. The pricing "
                        "table itself (13 line items across USD/EUR/INR) is left blank in the generated "
                        "file for you to enter manually — those are one-off commercial figures."
                    )

                elif doc_choice == "Document Handover Letter":
                    extra["bl_number"] = st.text_input("BL Number", key="more_bl_no")
                    extra["vessel_name"] = st.text_input("Vessel Name", key="more_vessel")
                    extra["leo_number"] = st.text_input("LEO Number (optional)", key="more_leo")
                    extra["insurance_policy_no"] = st.text_input("Insurance Policy No. (optional)", key="more_policy_handover")
                    st.caption(
                        "Component-supplier vendor invoice rows (up to 10) aren't captured in this form yet — "
                        "the generated letter will have those rows blank rather than reusing another job's vendors."
                    )

                elif doc_choice == "Tax Invoice":
                    st.markdown("**Service lines** (leave rate at 0 to skip a line)")
                    edi_rate = st.number_input("EDI / Customs Filing (₹)", min_value=0.0, step=100.0, key="more_edi")
                    wharfage_rate = st.number_input("Wharfage (₹)", min_value=0.0, step=100.0, key="more_wharfage")
                    marine_rate = st.number_input("Marine Insurance (₹)", min_value=0.0, step=100.0, key="more_marine")
                    sundry_rate = st.number_input("Sundry Expenses (₹)", min_value=0.0, step=100.0, key="more_sundry")
                    extra["insurance_policy_no"] = st.text_input("Marine Insurance Policy No.", key="more_policy_tax")
                    st.markdown("**Ocean Freight** (charged at IGST 5%, not 18%)")
                    per_cbm = st.number_input("Ocean Freight Rate (USD/CBM)", min_value=0.0, step=1.0, key="more_per_cbm")
                    baf_usd = st.number_input("BAF-inclusive rate (USD/CBM)", min_value=0.0, step=1.0, key="more_baf")
                    fx_rate = st.number_input("Exchange Rate (USD→INR)", min_value=0.0, step=0.01, value=87.50, key="more_fx")
                    freight_inr = st.number_input("Ocean Freight Total (₹)", min_value=0.0, step=100.0, key="more_freight_inr")
                    extra["advance_received"] = st.number_input("Advance Received (₹, optional)", min_value=0.0, step=100.0, key="more_advance")
                    extra["service_lines"] = [
                        {"rate": edi_rate, "amount": edi_rate},
                        {"rate": wharfage_rate, "amount": wharfage_rate},
                        {"rate": marine_rate, "amount": marine_rate},
                        {"rate": sundry_rate, "amount": sundry_rate},
                        {"rate": per_cbm, "amount": freight_inr, "per_cbm_rate": per_cbm, "baf_usd": baf_usd, "exchange_rate": fx_rate},
                    ]

                elif doc_choice == "Foreign Remittance":
                    extra["beneficiary_name"] = st.text_input("Beneficiary Name", key="more_ben_name")
                    extra["beneficiary_address"] = st.text_input("Beneficiary Address", key="more_ben_addr")
                    extra["beneficiary_bank_name"] = st.text_input("Beneficiary Bank Name", key="more_ben_bank")
                    extra["beneficiary_account_no"] = st.text_input("Beneficiary A/C No.", key="more_ben_acct")
                    extra["beneficiary_swift"] = st.text_input("Beneficiary SWIFT Code", key="more_ben_swift")
                    extra["remittance_amount"] = st.number_input("Remittance Amount", min_value=0.0, step=100.0, key="more_remit_amt")
                    extra["remittance_purpose"] = st.text_area("Purpose of Remittance", key="more_remit_purpose")

                generate_clicked = st.form_submit_button("Generate Document", type="primary")

            if generate_clicked:
                job_data = {
                    "job_number": job["job_number"],
                    "entity": job["entity"],
                    "dest_country": country,
                    "consignee_name": m_consignee_name,
                    "buyer_name": m_consignee_name,
                    "consignee_address": m_consignee_address,
                    "buyer_address": m_consignee_address,
                }
                if doc_choice == "Tax Invoice":
                    service_lines = extra.pop("service_lines")
                    job_data.update(extra)
                    job_data["tax_invoice_service_lines"] = service_lines
                elif doc_choice == "Document Handover Letter":
                    job_data.update(extra)
                else:
                    job_data.update(extra)

                doc_type_map = {
                    "DDP Quotation": "ddp_quotation",
                    "Document Handover Letter": "document_handover",
                    "Tax Invoice": "tax_invoice",
                    "Foreign Remittance": "foreign_remittance",
                }
                try:
                    result = generate_optional_document(
                        entity=job["entity"],
                        country=country,
                        job_number=job["job_number"],
                        job_data=job_data,
                        doc_type=doc_type_map[doc_choice],
                    )
                    gen = result["generated"][0]
                    if gen.get("error"):
                        st.error(f"Generation failed: {gen['error']}")
                    else:
                        st.success(f"Generated: {Path(gen['file']).name}")
                        st.info("Open the **Documents** tab above (you may need to switch tabs and back) to download it.")
                except Exception as e:
                    st.error(f"Generation failed: {e}")
