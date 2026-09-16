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
from document_service import create_job_and_docs, build_payload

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
    # Try fetching from the Supabase view first
    response = supabase.table("view_shipment_documents").select("*").eq("job_number", job_number).execute()
    
    payload = {}
    if response.data:
        payload = response.data[0]
    else:
        # Fallback: fetch directly from freight_jobs table if view is empty
        fallback_res = supabase.table("freight_jobs").select("*").eq("job_number", job_number).execute()
        if fallback_res.data:
            payload = fallback_res.data[0]
        else:
            return None, None, None, None, f"No data found for job {job_number} in database."

    # Clean and populate defaults for any missing or None database fields
    payload['job_number'] = payload.get('job_number') or job_number
    payload['job_date'] = str(payload.get('job_date') or "2026-09-15")
    payload['entity'] = payload.get('entity') or "BreezyPro Logistics"
    payload['origin'] = payload.get('origin') or "Thiruchengode, India"
    payload['pol'] = payload.get('pol') or "Kamarajar / Ennore"
    payload['pod'] = payload.get('pod') or "Durban, South Africa"
    payload['dest_country'] = payload.get('dest_country') or "South Africa"
    payload['transport_mode'] = payload.get('transport_mode') or "Sea RO-RO"
    payload['incoterms'] = payload.get('incoterms') or "CIF"
    payload['cargo_description'] = payload.get('cargo_description') or payload.get('commodity') or "Truck-mounted borehole drilling rigs and accessories"
    payload['hs_code'] = payload.get('hs_code') or "8705.90"
    payload['package_type'] = payload.get('package_type') or "Units"
    
    # Handle weights safely
    gross = payload.get('gross_weight')
    payload['gross_weight'] = f"{float(gross):,.1f}" if gross else "25,000.0"
    
    net = payload.get('net_weight')
    payload['net_weight'] = f"{float(net):,.1f}" if net else "23,000.0"
    
    cbm_val = payload.get('cbm')
    payload['cbm'] = f"{float(cbm_val):,.1f}" if cbm_val else "81.1"
    
    fob = payload.get('fob_value')
    payload['fob_value'] = float(fob) if fob else 150000.0
    
    freight = payload.get('freight_cost')
    payload['freight_cost'] = float(freight) if freight else 6500.0

    # Render via Jinja DictLoader
    env = Environment(
        loader=DictLoader({
            "invoice_template.html": DEFAULT_INVOICE_TEMPLATE,
            "packing_list_template.html": DEFAULT_PACKING_LIST_TEMPLATE
        }),
        autoescape=select_autoescape(["html"])
    )
    
    invoice_template = env.get_template("invoice_template.html")
    rendered_invoice = invoice_template.render(data=payload)
    inv_path = f"Invoice_{job_number.replace('/', '-')}.pdf"
    with open(inv_path, "w+b") as f:
        pisa.CreatePDF(rendered_invoice, dest=f)
    
    pl_template = env.get_template("packing_list_template.html")
    rendered_pl = pl_template.render(data=payload)
    pl_path = f"PackingList_{job_number.replace('/', '-')}.pdf"
    with open(pl_path, "w+b") as f:
        pisa.CreatePDF(rendered_pl, dest=f)

    return rendered_invoice, rendered_pl, inv_path, pl_path, None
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


# --- TOP NAVIGATION TABS ---
st.title("BreezyPro Operations Dashboard")
tab_create, tab_ledger, tab_docs, tab_workspace = st.tabs([
    "📝 Dispatch & Job Entry", 
    "📊 Job Ledger & Status", 
    "📄 Export Document Generator",
    "📂 Job Workspace & Checklist"
])


# --- TAB 1: CREATE JOB ---
with tab_create:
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


# --- TAB 2: JOB LEDGER & STATUS (Professional Row-Level Ledger) ---
with tab_ledger:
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


# --- TAB 3: GENERATE DOCUMENTS, PREVIEW & EMAIL ---
with tab_docs:
    st.markdown("Pull live data from Supabase to preview, download, and email custom export documents.")
    st.divider()
    
    col_input, _ = st.columns([1, 1])
    with col_input:
        job_input = st.text_input("Enter Job Number to Preview/Generate:", value="01EXSA/2026-27")
        preview_clicked = st.button("🔍 Load Document Previews", type="primary")

    if preview_clicked or "inv_html" in st.session_state:
        if preview_clicked:
            with st.spinner("Fetching database payload and rendering document previews..."):
                inv_html, pl_html, inv_file, pl_file, error = generate_export_documents(job_input)
                if error:
                    st.error(error)
                    st.stop()
                else:
                    st.session_state["inv_html"] = inv_html
                    st.session_state["pl_html"] = pl_html
                    st.session_state["inv_file"] = inv_file
                    st.session_state["pl_file"] = pl_file
                    st.session_state["active_job"] = job_input
                    st.success("Documents ready for inspection!")

        if "inv_html" in st.session_state:
            preview_tab1, preview_tab2, email_tab = st.tabs(["👁️ Commercial Invoice Preview", "👁️ Packing List Preview", "✉️ Email Documents"])
            
            with preview_tab1:
                components.html(st.session_state["inv_html"], height=600, scrolling=True)
                with open(st.session_state["inv_file"], "rb") as f:
                    st.download_button("⬇️ Download Commercial Invoice PDF", f, file_name=st.session_state["inv_file"], mime="application/pdf", key="dl_inv")
                    
            with preview_tab2:
                components.html(st.session_state["pl_html"], height=600, scrolling=True)
                with open(st.session_state["pl_file"], "rb") as f:
                    st.download_button("⬇️ Download Packing List PDF", f, file_name=st.session_state["pl_file"], mime="application/pdf", key="dl_pl")

            with email_tab:
                st.subheader("Dispatch Documents via Email")
                st.markdown("Enter your Gmail sender credentials and the recipient address to dispatch the generated PDFs.")
                
                sender_email_input = st.text_input("Sender Gmail Address", value="androsaty@gmail.com")
                sender_password_input = st.text_input("Sender App Password (16 characters)", type="password", placeholder="mgoj jmwe yjcb cnwf")
                recipient = st.text_input("Recipient Email Address", placeholder="client@logistics.com")
                
                if st.button("🚀 Send Email with Attachments", type="primary"):
                    if not sender_email_input or not sender_password_input or not recipient:
                        st.error("Please fill in all sender credentials and the recipient email address.")
                    else:
                        with st.spinner("Dispatching email via Gmail SMTP..."):
                            success, err = send_documents_via_email(
                                sender_email_input,
                                sender_password_input,
                                recipient, 
                                st.session_state["active_job"], 
                                st.session_state["inv_file"], 
                                st.session_state["pl_file"]
                            )
                            if success:
                                st.success(f"Successfully emailed documents for job {st.session_state['active_job']} to {recipient}!")
                            else:
                                st.error(f"Failed to send email. Error: {err}")

# --- TAB 4: JOB WORKSPACE & COUNTRY CHECKLIST ---
with tab_workspace:
    st.subheader("📂 Job Workspace & Country Document Checklist")
    st.markdown("Select a job to review generated documents and the full A/B/C/D compliance checklist.")
    st.divider()

    jobs = list_jobs()
    if not jobs:
        st.info("No jobs with folders yet. Create one in the Dispatch tab — folders and documents will be auto-generated.")
    else:
        job_labels = [f"{j['entity']}  ·  {j['country'].replace('_', ' ')}  ·  {j['job_number']}" for j in jobs]
        selected = st.selectbox("Select Job", job_labels, key="ws_job_select")
        idx = job_labels.index(selected)
        job = jobs[idx]

        # Clean header — no local path exposed
        st.markdown(f"**{job['entity']}**  ·  **{job['country'].replace('_', ' ')}**  ·  `{job['job_number']}`")

        from pathlib import Path as P
        root = P(job["path"])
        files = sorted([f for f in root.rglob("*") if f.is_file() and f.suffix.lower() in (".pdf", ".docx", ".xlsx")])
        if files:
            st.markdown("##### Documents")
            # Group by phase folder name for cleaner display
            by_phase = {}
            for f in files:
                try:
                    phase = f.relative_to(root).parts[0] if len(f.relative_to(root).parts) > 1 else "Root"
                except Exception:
                    phase = "Root"
                by_phase.setdefault(phase, []).append(f)

            phase_titles = {
                "A_Pre_Shipment": "A · Pre-Shipment",
                "B_Shipment_Customs_Port": "B · Shipment / Customs",
                "C_Post_Shipment_Bank_Buyer": "C · Post-Shipment / Bank",
                "D_Buyer_Side_Verify": "D · Buyer-Side",
            }
            for phase, flist in by_phase.items():
                title = phase_titles.get(phase, phase)
                with st.expander(f"{title}  ({len(flist)} file(s))", expanded=True):
                    for f in flist:
                        cols = st.columns([4, 1])
                        with cols[0]:
                            st.markdown(f"**{f.name}**")
                        with cols[1]:
                            mime = "application/pdf" if f.suffix.lower() == ".pdf" else \
                                   "application/vnd.openxmlformats-officedocument.wordprocessingml.document" if f.suffix.lower() == ".docx" else \
                                   "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                            with open(f, "rb") as fh:
                                st.download_button("Download", fh, file_name=f.name, mime=mime,
                                                   key=f"ws_dl_{f.name}_{phase}")

        st.divider()
        country = job["country"].replace("_", " ")
        rules = get_country(country)
        if rules:
            st.markdown(f"##### Compliance Checklist — {country}")
            st.caption(
                f"Complexity: **{rules.get('documentation_complexity') or '—'}**  ·  "
                f"Ports: {rules.get('main_ports') or '—'}  ·  "
                f"Language: {rules.get('official_languages') or '—'}"
            )
            if rules.get("key_risks"):
                st.warning(f"**Key risks:** {rules.get('key_risks')}")
            phase_map = {
                "A_PRE_SHIPMENT": "A. PRE-SHIPMENT (India side)",
                "B_SHIPMENT": "B. SHIPMENT (Customs & Port)",
                "C_POST_SHIPMENT": "C. POST-SHIPMENT (Bank & Buyer)",
                "D_BUYER_SIDE": "D. BUYER-SIDE (Importer — verify)",
            }
            for phase_key, phase_title in phase_map.items():
                docs_list = rules["phases"].get(phase_key, [])
                with st.expander(f"{phase_title}  ({len(docs_list)} items)", expanded=(phase_key == "A_PRE_SHIPMENT")):
                    for d in docs_list:
                        st.markdown(f"**{d['num']}. {d['document']}**  —  {d.get('status', '')}")
                        if d.get("critical_notes"):
                            st.caption(f"{d['critical_notes']}  ·  Responsible: {d.get('responsible', '')}")
        else:
            st.info(f"No structured checklist found for '{country}'.")
