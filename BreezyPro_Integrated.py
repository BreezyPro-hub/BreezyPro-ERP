import os
import sys
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders
from pathlib import Path
from datetime import datetime
import mimetypes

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

# --- SIDEBAR NAV & WIDE LAYOUT STYLING ---
st.markdown("""
<style>
/* --- PAGE LAYOUT REFINEMENTS --- */
.block-container {
    padding-top: 1.5rem !important;
    padding-bottom: 1rem !important;
    max-width: 98% !important; 
}
header[data-testid="stHeader"] {
    display: none !important;
}
h1 {
    margin-top: -2rem !important;
    padding-top: 0 !important;
}

/* --- SIDEBAR NAV STYLING --- */
section[data-testid="stSidebar"] div[data-testid="stWidgetLabel"] p {
    font-size: 1.05rem !important;
    font-weight: 800 !important;
    letter-spacing: 0.02em;
    text-transform: uppercase;
    color: #31333F;
    margin-bottom: 0.2rem !important;
}

section[data-testid="stSidebar"] div[role="radiogroup"] label {
    padding: 0.5rem 0.5rem !important;
    margin-bottom: 0.25rem !important;
    border-radius: 8px !important;
    min-height: 38px;               
    display: flex !important;
    align-items: center !important;
    transition: background-color 0.15s ease;
}
section[data-testid="stSidebar"] div[role="radiogroup"] label:hover {
    background-color: rgba(255, 75, 75, 0.08);
}

section[data-testid="stSidebar"] div[role="radiogroup"] label p {
    font-size: 1.0rem !important;
    font-weight: 700 !important;
    line-height: 1.4 !important;
}

section[data-testid="stSidebar"] {
    min-width: 220px !important;
    max-width: 260px !important;
}

@media (max-width: 640px) {
    section[data-testid="stSidebar"] div[role="radiogroup"] label p {
        font-size: 0.95rem !important;
    }
    section[data-testid="stSidebar"] div[role="radiogroup"] label {
        min-height: 40px;           
    }
}

div[data-testid="stWidgetLabel"] p {
    font-size: 0.95rem !important;
    font-weight: 600 !important;
}

.stMarkdown p {
    font-size: 1rem !important;
    line-height: 1.5 !important;
}

[data-testid="stCaptionContainer"] p {
    font-size: 0.9rem !important;
    line-height: 1.4 !important;
}

.stTextInput input,
.stNumberInput input,
.stTextArea textarea,
div[data-baseweb="select"] * {
    font-size: 0.95rem !important;
}

.stButton button,
.stFormSubmitButton button,
.stDownloadButton button {
    font-size: 1rem !important;
    font-weight: 600 !important;
    padding: 0.5rem 1rem !important;
    min-height: 40px;               
}

button[data-baseweb="tab"] p {
    font-size: 1rem !important;
    font-weight: 600 !important;
}

h3, .stMarkdown strong {
    font-weight: 700 !important;
}
</style>
""", unsafe_allow_html=True)

# --- SECRETS (Streamlit secrets → env vars) ---
def _secret(key: str, default: str = "") -> str:
    try:
        if key in st.secrets:
            return str(st.secrets[key])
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
if "active_job" not in st.session_state:
    st.session_state["active_job"] = None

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

if not DB_URI or not SUPABASE_URL or not SUPABASE_KEY:
    st.error("Missing database secrets.")
    st.stop()

@st.cache_resource
def init_connection():
    return create_engine(DB_URI)

engine = init_connection()
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

def generate_export_documents(job_number: str):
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
        return None, None, None, None, f"No data found for job {job_number}."

    entity = job.get("entity") or "BreezyPro"
    entity_key = "ArkEx" if "arkex" in str(entity).lower() else "BreezyPro"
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

def send_documents_via_email(sender_email: str, sender_password: str, recipient_email: str, job_number: str, inv_path: str, pl_path: str):
    SMTP_SERVER, SMTP_PORT = "smtp.gmail.com", 587
    msg = MIMEMultipart()
    msg['From'], msg['To'], msg['Subject'] = sender_email, recipient_email, f"Export Documentation - Job Reference: {job_number}"
    msg.attach(MIMEText(f"Dear Team,\n\nPlease find attached the Commercial Invoice and Packing List for export job {job_number}.\n\nBest regards,\nBreezyPro Logistics Operations", 'plain'))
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


# --- SIDEBAR NAVIGATION & GLOBAL STATE ---
st.title("BreezyPro Operations Dashboard")
PAGES = [
    "📝 Dispatch & Job Entry",
    "📊 Job Ledger & Status",
    "📄 Export Document Generator",
    "📂 Job Workspace & Checklist",
]
page = st.sidebar.radio("Navigate", PAGES, key="nav_page")

# GLOBAL ACTIVE JOB DISPLAY
st.sidebar.divider()
if st.session_state["active_job"]:
    st.sidebar.success(f"📌 **Active Job:**\n\n`{st.session_state['active_job']}`")
else:
    st.sidebar.info("📌 **No Job Selected**\n\nSelect a job in the Ledger or Workspace to set it globally.")


# --- PAGE 1: CREATE JOB ---
if page == "📝 Dispatch & Job Entry":
    st.markdown("Log new export movements, edit active jobs, and enforce statutory compliance rules.")
    
    all_countries = list_countries()
    compliance_db = {}
    for c in all_countries:
        rules = get_country(c) or {}
        ports_str = rules.get("main_ports") or "Main port"
        ports = [x.strip() for x in ports_str.replace("/", ",").split(",") if x.strip()]
        compliance_db[c.title() if c != "IVORY COAST" else "Ivory Coast"] = {
            "ports": ports or ["Main Port"],
            "cert": None, "license": None, "tracking": None,
            "risk": rules.get("key_risks") or "See full country checklist",
            "raw_key": c,
        }
    country_list = sorted(compliance_db.keys()) + ["Other"]

    # --- DB FETCH FOR AUTO-FILL ---
    try:
        with engine.connect() as conn:
            db_records = conn.execute(text("SELECT * FROM freight_jobs ORDER BY job_date DESC")).mappings().fetchall()
            db_jobs_dict = {row["job_number"]: dict(row) for row in db_records}
    except Exception:
        db_jobs_dict = {}

    cloud_jobs = list_jobs()
    cloud_jobs_map = {j["job_number"]: j["country"].replace("_", " ") for j in cloud_jobs}
    job_options = list(db_jobs_dict.keys())

    # --- TOP TOGGLE BAR ---
    st.divider()
    mode_c1, mode_c2 = st.columns([1, 2])
    with mode_c1:
        entry_mode = st.radio("Entry Mode", ["➕ Create New Job", "✏️ Edit Existing / WIP"], horizontal=True)
        
    with mode_c2:
        if entry_mode == "✏️ Edit Existing / WIP":
            if not job_options:
                st.warning("No jobs found in database to edit.")
                edit_target = None
            else:
                idx = 0
                if st.session_state["active_job"] in job_options:
                    idx = job_options.index(st.session_state["active_job"])
                edit_target = st.selectbox("Select Active Job to Load & Edit", job_options, index=idx)
                
                # Sync global state if they pick a different job here
                if edit_target and edit_target != st.session_state["active_job"]:
                    st.session_state["active_job"] = edit_target
                    st.rerun()
        else:
            edit_target = None

    db_job = db_jobs_dict.get(edit_target, {}) if edit_target else {}

    # --- VALUE RESOLVERS ---
    def safe_idx(lst, val, default=0):
        try:
            if isinstance(val, str):
                for i, item in enumerate(lst):
                    if isinstance(item, str) and item.lower() == val.lower():
                        return i
            return lst.index(val)
        except ValueError:
            return default

    v_job_no = db_job.get("job_number", "") if edit_target else ""
    v_entity = db_job.get("entity", "ArkEx")
    
    v_country = "Other"
    if edit_target:
        c_raw = cloud_jobs_map.get(edit_target, "")
        for c in country_list:
            if c.upper() == c_raw.upper():
                v_country = c
                break

    v_pod = db_job.get("pod", "")
    v_origin = db_job.get("origin", "Thiruchengode, India")
    v_pol = db_job.get("pol", "Kamarajar / Ennore")
    
    hs_code_list = [
        "8430.41 - Boring/Sinking Machinery (Self-Propelled)", "8430.49 - Boring/Sinking Machinery (Not Self-Propelled)",
        "8431.43 - Parts for Boring/Sinking Machinery", "8705.90 - Special Purpose Motor Vehicles (Drilling Trucks)",
        "9403.30 - Wooden Furniture (Office)", "9403.40 - Wooden Furniture (Kitchen)",
        "9403.50 - Wooden Furniture (Bedroom)", "9403.60 - Other Wooden Furniture", "Custom/Other"
    ]
    v_cargo = db_job.get("cargo_description", "Truck-mounted borehole drilling rigs and accessories")
    
    # Force the database value to act as text to prevent TypeErrors
    raw_hs = db_job.get("hs_code")
    v_hs = str(raw_hs) if raw_hs else "8430.41"
    idx_hs = next((i for i, opt in enumerate(hs_code_list) if v_hs in opt), 0)
    
    v_pkg = db_job.get("package_type", "Units")
    v_gw = float(db_job.get("gross_weight") or 25000.0)
    v_nw = float(db_job.get("net_weight") or 23000.0)
    v_cbm = float(db_job.get("cbm") or 111.71)
    
    v_tmode = db_job.get("transport_mode", "Sea RO-RO")
    v_inco = db_job.get("incoterms", "CIF")
    v_fob = float(db_job.get("fob_value") or 150000.0)
    v_freight = float(db_job.get("freight_cost") or 21113.19)
    v_fdi = db_job.get("fdi_number", "")
    
    raw_date = db_job.get("job_date")
    try:
        v_date = datetime.strptime(str(raw_date), "%Y-%m-%d").date() if raw_date else datetime.today().date()
    except:
        try:
            v_date = raw_date.date()
        except:
            v_date = datetime.today().date()
    if not v_date:
        v_date = datetime.today().date()

    # --- SECTION 1: ROUTING & COMPLIANCE ---
    st.subheader("📍 Routing & Statutory Compliance")
    with st.container(border=True):
        col_r1, col_r2 = st.columns(2)
        with col_r1:
            if entry_mode == "➕ Create New Job":
                job_number = st.text_input("Job Reference (e.g., 03EXAF/2026-27)", value="")
            else:
                job_number = st.text_input("Job Reference", value=v_job_no, disabled=True)
                
            entity = st.selectbox("Operating Entity", ["ArkEx", "BreezyPro"], index=safe_idx(["ArkEx", "BreezyPro"], v_entity))
            job_status = st.selectbox("Job Lifecycle Status", ["Draft", "Finalized", "Completed"])
            job_date = st.date_input("Job Date", value=v_date)
            origin = st.text_input("Origin", value=v_origin)
            pol = st.selectbox("Port of Loading", ["Kamarajar / Ennore", "Chennai", "Mumbai"], index=safe_idx(["Kamarajar / Ennore", "Chennai", "Mumbai"], v_pol))
            
        with col_r2:
            dest_country = st.selectbox("Destination Country", country_list, index=safe_idx(country_list, v_country))
            
            statutory_cert, statutory_license, tracking_note = None, None, None
            rules = {}
            if dest_country != "Other":
                rules = compliance_db[dest_country]
                pod = st.selectbox("Port of Discharge", rules["ports"], index=safe_idx(rules["ports"], v_pod))
                st.info(f"**Compliance Alert:** {rules['risk']}")
                
                if rules["cert"]:
                    statutory_cert = st.text_input(f"Required Certificate: {rules['cert']}")
                if rules["license"]:
                    statutory_license = st.text_input(f"Required License/Permit: {rules['license']}")
                if rules["tracking"]:
                    tracking_note = st.text_input(f"Cargo Tracking Note: {rules['tracking']}")
            else:
                pod = st.text_input("Enter Port of Discharge", value=v_pod)
                statutory_license = st.text_input("Import License / FDI Number", value=v_fdi)

    # --- SECTION 2: CARGO SPECIFICATIONS & DIMENSIONS ---
    st.subheader("📦 Cargo Specifications & Dimensions")
    with st.container(border=True):
        col_c1, col_c2 = st.columns(2)
        with col_c1:
            cargo_desc = st.text_area("Commodity", value=v_cargo, height=110)
            selected_hs = st.selectbox("HS Code", hs_code_list, index=idx_hs)
            if selected_hs == "Custom/Other":
                hs_code = st.text_input("Enter Custom HS Code", value=v_hs if idx_hs == 0 else "")
            else:
                hs_code = selected_hs.split(" - ")[0] 
            package_type = st.selectbox("Package Type", ["Units", "Wooden Crates", "Pallets", "Containers"], index=safe_idx(["Units", "Wooden Crates", "Pallets", "Containers"], v_pkg))
            
            wt_c1, wt_c2 = st.columns(2)
            with wt_c1:
                gross_weight = st.number_input("Gross Weight (KGs)", min_value=0.0, step=0.1, value=v_gw)
            with wt_c2:
                net_weight = st.number_input("Net Weight (KGs)", min_value=0.0, step=0.1, value=v_nw)

        with col_c2:
            st.markdown("**CBM Calculator**")
            dim_col1, dim_col2 = st.columns(2)
            with dim_col1:
                qty = st.number_input("Quantity", min_value=1, value=1)
            with dim_col2:
                dim_unit = st.selectbox("Unit", ["Meters", "Centimeters", "Inches"])
                
            d1, d2, d3 = st.columns(3)
            # Default to 0 so the calculator starts blank and forces live calculation
            l = d1.number_input("L", min_value=0.0, value=11.40)
            w = d2.number_input("W", min_value=0.0, value=2.47)
            h = d3.number_input("H", min_value=0.0, value=3.81)
            
            if dim_unit == "Meters":
                raw_cbm = l * w * h * qty
            elif dim_unit == "Centimeters":
                raw_cbm = (l * w * h * qty) / 1000000.0
            else:
                raw_cbm = (l * w * h * qty) / 61023.744
            
            calculated_cbm = float(round(raw_cbm, 2))
            
            # Show the live mathematical result instantly above the input box
            st.markdown(f"> **Live Math:** `{l} x {w} x {h} x {qty} = {calculated_cbm} CBM`")
            
            # Smart Routing: If user manually changes dimensions, auto-update the CBM box. 
            # Otherwise, keep the previously billed CBM from the database.
            is_default_dims = (l == 11.40 and w == 2.47 and h == 3.81)
            if entry_mode == "✏️ Edit Existing / WIP" and is_default_dims:
                active_cbm = v_cbm
            else:
                active_cbm = calculated_cbm
                
            cbm = st.number_input("Billed Volume (CBM) - Actual", min_value=0.0, step=0.1, value=active_cbm)

    # --- SECTION 3: FINANCIALS & COMMERCIAL TERMS ---
    st.subheader("💰 Financials & Commercial Terms")
    with st.container(border=True):
        
        curr_c1, curr_c2, _ = st.columns([2, 2, 4])
        with curr_c1:
            currency_mode = st.radio("Display Currency", ["USD ($)", "INR (₹)"], horizontal=True)
        with curr_c2:
            fx_rate = 1.0
            if currency_mode == "INR (₹)":
                fx_rate = st.number_input("Live USD→INR Exchange Rate", min_value=1.0, value=95.80, step=0.10)
        
        col_f1, col_f2 = st.columns(2)
        
        with col_f1:
            st.markdown("**Commercial Routing & Value**")
            transport_mode = st.selectbox("Transport Mode", ["Sea RO-RO", "Sea 40' Flat Rack", "Sea FCL", "Sea LCL", "Air"], index=safe_idx(["Sea RO-RO", "Sea 40' Flat Rack", "Sea FCL", "Sea LCL", "Air"], v_tmode))
            incoterms = st.selectbox("Incoterms", ["CIF", "CFR", "FOB", "EXW"], index=safe_idx(["CIF", "CFR", "FOB", "EXW"], v_inco))
            
            lbl_curr = "INR" if currency_mode == "INR (₹)" else "USD"
            fob_val_input = st.number_input(f"FOB Value ({lbl_curr})", min_value=0.0, step=100.0, value=float(round(v_fob * fx_rate, 2)))
            
        with col_f2:
            st.markdown("**Freight & Handling Adjustments**")
            
            if entry_mode == "✏️ Edit Existing / WIP":
                est_ocean = float(round(v_freight * fx_rate, 2))
                est_origin = float(round(700.0 * fx_rate, 2))
            else:
                chargeable_cbm = max(cbm, gross_weight / 1000.0)
                if transport_mode == "Sea RO-RO":
                    base_ocean = cbm * 189.0
                    base_origin = 700.0
                elif transport_mode == "Sea 40' Flat Rack":
                    base_ocean = 18833.0 * qty
                    base_origin = 1611.0 * qty
                elif transport_mode == "Sea LCL":
                    base_ocean = chargeable_cbm * 120.0
                    base_origin = 250.0 + (chargeable_cbm * 15.0)
                elif transport_mode == "Sea FCL":
                    base_ocean = 4500.0 * qty
                    base_origin = 500.0 * qty
                elif transport_mode == "Air":
                    vol_kg = cbm * 167.0
                    chargeable_kg = max(gross_weight, vol_kg)
                    base_ocean = chargeable_kg * 4.50
                    base_origin = 300.0
                else:
                    base_ocean = 6500.0
                    base_origin = 700.0
                    
                est_ocean = float(round(base_ocean * fx_rate, 2))
                est_origin = float(round(base_origin * fx_rate, 2))
            
            r_c1, r_c2 = st.columns(2)
            with r_c1:
                freight_cost_input = st.number_input(f"Ocean Freight ({lbl_curr})", value=est_ocean)
            with r_c2:
                origin_handling_input = st.number_input(f"Origin Handling ({lbl_curr})", value=est_origin)

        db_fob = fob_val_input / fx_rate if currency_mode == "INR (₹)" else fob_val_input
        db_freight = freight_cost_input / fx_rate if currency_mode == "INR (₹)" else freight_cost_input
        db_origin = origin_handling_input / fx_rate if currency_mode == "INR (₹)" else origin_handling_input

    st.markdown("<br>", unsafe_allow_html=True)
    btn_text = "💾 Update Freight Job & Overwrite Documents" if entry_mode == "✏️ Edit Existing / WIP" else "💾 Save New Job & Run Compliance"
    submitted = st.button(btn_text, type="primary", use_container_width=True)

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
            st.session_state["active_job"] = job_number
            fdi_val = statutory_license if statutory_license else None
            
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
                    job_date = EXCLUDED.job_date,
                    transport_mode = EXCLUDED.transport_mode,
                    cargo_description = EXCLUDED.cargo_description,
                    origin = EXCLUDED.origin,
                    pol = EXCLUDED.pol,
                    pod = EXCLUDED.pod,
                    package_type = EXCLUDED.package_type,
                    gross_weight = EXCLUDED.gross_weight,
                    net_weight = EXCLUDED.net_weight,
                    cbm = EXCLUDED.cbm,
                    incoterms = EXCLUDED.incoterms,
                    hs_code = EXCLUDED.hs_code,
                    fob_value = EXCLUDED.fob_value,
                    freight_cost = EXCLUDED.freight_cost,
                    fdi_number = EXCLUDED.fdi_number;
            """)
            
            params = {
                "job_number": job_number, "entity": entity, "job_date": job_date, 
                "transport_mode": transport_mode, "cargo_desc": cargo_desc,
                "origin": origin, "pol": pol, "pod": pod, "package_type": package_type, 
                "gross_weight": gross_weight, "net_weight": net_weight, "cbm": cbm,
                "incoterms": incoterms, "hs_code": hs_code, 
                "fob_value": db_fob, "freight_cost": db_freight, "fdi_number": fdi_val
            }
            
            try:
                with engine.begin() as conn:  
                    conn.execute(insert_query, params)
                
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
                    "fob_value": db_fob,
                    "freight_cost": db_freight,
                    "origin_handling": db_origin, 
                }
                try:
                    with st.spinner("Syncing payload to Supabase cloud..."):
                        result = create_job_and_docs(
                            entity=entity,
                            country=country_key,
                            job_number=job_number,
                            job_data=job_data,
                        )
                    st.success(f"✅ Compliance Passed. Job {job_number} saved + updated documents pushed to cloud.")
                    st.info("Open **Job Workspace & Checklist** to download your refreshed documents directly from Supabase.")
                except Exception as folder_err:
                    st.success(f"✅ Job {job_number} saved to database.")
                    st.warning(f"Folder/document generation issue: {folder_err}")
            except Exception as e:
                st.error(f"Database error: {e}")


# --- PAGE 2: JOB LEDGER & STATUS ---
elif page == "📊 Job Ledger & Status":
    st.subheader("📊 Operational Job Ledger & Status Tracking")
    st.markdown("Filter jobs below, then **select a job** to open its detail panel and set it as active.")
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
                idx = 0
                if st.session_state["active_job"] in job_options:
                    idx = job_options.index(st.session_state["active_job"]) + 1
                
                selected_job_no = st.selectbox(
                    "Select a job to view full details & set it as the active job",
                    options=["— Select job —"] + job_options,
                    index=idx,
                    key="ledger_job_select"
                )
                if selected_job_no and selected_job_no != "— Select job —":
                    if st.session_state["active_job"] != selected_job_no:
                        st.session_state["active_job"] = selected_job_no
                        st.rerun() 
                    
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
                        st.info("Navigate to the **Job Workspace** tab to download generated documents for this shipment.")

    except Exception as e:
        st.warning(f"Could not load job ledger table: {e}")


# --- PAGE 3: GENERATE DOCUMENTS & MASTER TEMPLATES ---
elif page == "📄 Export Document Generator":
    st.markdown("Generate **Export Invoice** and **Export Packing List** (standard India export layout) from job data.")
    
    with st.expander("📥 Download Blank Master Templates", expanded=False):
        st.caption("Download the raw Excel templates to calculate manual quotes outside the system.")
        t_c1, t_c2 = st.columns(2)
        
        template_dir = ERP_ROOT / "00_Masters" / "Templates" / "Common"
        fr_file = template_dir / "CLEAN_DDP_FR_Template.xlsx"
        roro_file = template_dir / "CLEAN_DDP_RORO_Template.xlsx"
        
        with t_c1:
            if roro_file.exists():
                with open(roro_file, "rb") as f:
                    st.download_button("🚢 Download DDP (RO-RO) Template", f, file_name=roro_file.name, mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", use_container_width=True)
            else:
                st.button("🚢 DDP (RO-RO) Template Missing", disabled=True, use_container_width=True)
                
        with t_c2:
            if fr_file.exists():
                with open(fr_file, "rb") as f:
                    st.download_button("🏗️ Download DDP (Flat Rack) Template", f, file_name=fr_file.name, mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", use_container_width=True)
            else:
                st.button("🏗️ DDP (Flat Rack) Template Missing", disabled=True, use_container_width=True)

    st.divider()

    col_input, _ = st.columns([1, 1])
    with col_input:
        job_input = st.text_input("Job Number", value=st.session_state["active_job"] if st.session_state["active_job"] else "")
        preview_clicked = st.button("Generate PDFs", type="primary")

    if preview_clicked or "inv_file" in st.session_state:
        if preview_clicked:
            if job_input != st.session_state["active_job"]:
                st.session_state["active_job"] = job_input
                st.rerun()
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
        st.info("No active jobs found in Supabase Storage. Create a job in **Dispatch & Job Entry** first.")
    else:
        job_labels = [f"{j['entity']}  |  {j['country']}  |  {j['job_number']}" for j in jobs]
        
        idx = 0
        if st.session_state["active_job"]:
            for i, j in enumerate(jobs):
                if j["job_number"] == st.session_state["active_job"]:
                    idx = i
                    break
                    
        selected = st.selectbox("Job", job_labels, index=idx, key="ws_job_select")
        job = jobs[job_labels.index(selected)]
        
        if job["job_number"] != st.session_state["active_job"]:
            st.session_state["active_job"] = job["job_number"]
            st.rerun()

        root = Path(job["path"])
        country = job["country"].replace("_", " ")
        
        try:
            view = build_checklist_view(country, root)
            if not view.get("phases"):
                raise ValueError("Empty phases returned")
            s = view["summary"]
        except Exception:
            import json
            status_file = root / "_Checklist_Status.json"
            saved_status = {}
            if status_file.exists():
                try:
                    with open(status_file, "r", encoding="utf-8") as f:
                        saved_status = json.load(f)
                except: pass

            def get_stat(phase_k, n):
                st_dict = saved_status.get(phase_k, {})
                return st_dict.get(str(n), st_dict.get(n, "Pending"))

            default_phases = [
                {"key": "A_Pre_Shipment", "title": "A · Pre-Shipment", "docs": [
                    {"num": 1, "document": "Commercial Invoice", "saved_status": get_stat("A_Pre_Shipment", 1)},
                    {"num": 2, "document": "Packing List", "saved_status": get_stat("A_Pre_Shipment", 2)},
                    {"num": 3, "document": "Export Valuation Declaration", "saved_status": get_stat("A_Pre_Shipment", 3)},
                    {"num": 4, "document": "Booking Confirmation / DDP Quote", "saved_status": get_stat("A_Pre_Shipment", 4)},
                ]},
                {"key": "B_Shipment_Customs_Port", "title": "B · Shipment / Customs", "docs": [
                    {"num": 1, "document": "Customs Shipping Bill", "saved_status": get_stat("B_Shipment_Customs_Port", 1)},
                    {"num": 2, "document": "VGM Declaration", "saved_status": get_stat("B_Shipment_Customs_Port", 2)},
                    {"num": 3, "document": "Draft Bill of Lading", "saved_status": get_stat("B_Shipment_Customs_Port", 3)},
                    {"num": 4, "document": "Original Bill of Lading (OBL)", "saved_status": get_stat("B_Shipment_Customs_Port", 4)},
                ]},
                {"key": "C_Post_Shipment_Bank_Buyer", "title": "C · Post-Shipment / Bank", "docs": [
                    {"num": 1, "document": "Bank Covering Letter", "saved_status": get_stat("C_Post_Shipment_Bank_Buyer", 1)},
                    {"num": 2, "document": "Foreign Remittance Certificate", "saved_status": get_stat("C_Post_Shipment_Bank_Buyer", 2)},
                    {"num": 3, "document": "e-BRC / Bank Realization", "saved_status": get_stat("C_Post_Shipment_Bank_Buyer", 3)},
                ]}
            ]
            
            t_docs = sum(len(p["docs"]) for p in default_phases)
            done_docs = sum(1 for p in default_phases for d in p["docs"] if d["saved_status"] in ["Done", "N/A"])
            in_prog = sum(1 for p in default_phases for d in p["docs"] if d["saved_status"] == "In Progress")
            
            view = {
                "phases": default_phases,
                "complexity": "Standard (Unmapped Country)",
                "ports": "Any Port",
                "languages": "English",
                "key_risks": "Unmapped Country: Verify local import rules, ECTN, and licensing manually.",
                "summary": {
                    "pct": int((done_docs / t_docs) * 100) if t_docs else 0, 
                    "done": done_docs, 
                    "pending": t_docs - done_docs - in_prog, 
                    "in_progress": in_prog
                }
            }
            s = view["summary"]

        h1, h2, h3, h4 = st.columns([2, 1, 1, 1])
        with h1:
            st.markdown(f"### `{job['job_number']}`")
            st.caption(f"{job['entity']} · {country}")
        h2.metric("Complete", f"{s['pct']}%")
        h3.metric("Done", s["done"])
        h4.metric("Left", s["pending"] + s["in_progress"])

        sub_overview, sub_docs, sub_check, sub_more = st.tabs(["Overview", "☁️ Documents (Cloud Stream)", "Checklist", "➕ Generate More"])

        # ----- Overview -----
        with sub_overview:
            c1, c2 = st.columns(2)
            with c1:
                st.markdown("**Country profile**")
                st.write(f"Complexity: **{view.get('complexity') or '—'}**")
                st.write(f"Ports: **{view.get('ports') or '—'}**")
                st.write(f"Language: **{view.get('languages') or '—'}**")
            with c2:
                st.markdown("**Phase snapshot**")
                for phase in view["phases"]:
                    n_done = sum(1 for d in phase["docs"] if d["saved_status"] in ("Done", "N/A"))
                    n_tot = len(phase["docs"])
                    label = phase["title"].split("(")[0].strip()
                    st.progress(n_done / n_tot if n_tot else 0, text=f"{label}: {n_done}/{n_tot}")
            if view.get("key_risks"):
                st.warning(f"**Risks:** {view['key_risks']}")

        # ----- Native Download Buttons (Cloud Stream) -----
        with sub_docs:
            st.info("These buttons securely stream the raw file directly from Supabase memory to your computer, completely bypassing browser caching and PDF text-render bugs.")
            cloud_prefix = job.get("cloud_path")
            phase_titles = {
                "A_Pre_Shipment": "A · Pre-Shipment",
                "B_Shipment_Customs_Port": "B · Shipment / Customs",
                "C_Post_Shipment_Bank_Buyer": "C · Post-Shipment / Bank",
                "D_Buyer_Side_Verify": "D · Buyer-Side",
            }
            found_files = False
            
            if cloud_prefix:
                for phase_key, phase_label in phase_titles.items():
                    phase_path = f"{cloud_prefix}/{phase_key}"
                    try:
                        objects = supabase.storage.from_("breezypro-docs").list(path=phase_path)
                        valid_files = [obj for obj in objects if obj.get("name") and not obj.get("name").startswith(".")]
                        if valid_files:
                            found_files = True
                            st.markdown(f"**{phase_label}**")
                            for obj in valid_files:
                                c1, c2 = st.columns([5, 1])
                                c1.write(obj["name"])
                                file_path = f"{phase_path}/{obj['name']}"
                                
                                # Fetch raw bytes securely directly from cloud memory
                                try:
                                    file_bytes = supabase.storage.from_("breezypro-docs").download(file_path)
                                    mime_type, _ = mimetypes.guess_type(obj["name"])
                                    
                                    c2.download_button(
                                        label="Download File",
                                        data=file_bytes,
                                        file_name=obj["name"],
                                        mime=mime_type or "application/octet-stream",
                                        key=f"dl_{obj['name']}_{job['job_number']}",
                                        use_container_width=True
                                    )
                                except Exception as dl_e:
                                    c2.error("Fetching...")
                    except Exception as e:
                        pass 

            if not found_files:
                st.info("No documents found in the cloud yet. Save the job from Dispatch or use Export Document Generator.")

        # ----- Checklist -----
        with sub_check:
            if not view["phases"]:
                st.info(f"Checklist not available locally. Re-save this job from Dispatch to generate the local JSON structure.")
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
                        safe_id = d.get('key', f"{phase_key}_{d.get('num', 0)}")
                        new_st = st.selectbox(
                            "Status",
                            STATUS_OPTIONS,
                            index=STATUS_OPTIONS.index(d["saved_status"]) if d["saved_status"] in STATUS_OPTIONS else 0,
                            key=f"st_{safe_id}_{job['job_number']}",
                            label_visibility="collapsed",
                        )
                        if new_st != d["saved_status"]:
                            update_item_status(root, phase_key, d["num"], new_st)
                            st.rerun()

        # ----- Generate More -----
        with sub_more:
            st.caption(
                "These aren't generated automatically for every job — DDP Quotation happens before "
                "booking, and not every job needs a Tax Invoice or remittance letter yet. Fill in the "
                "fields relevant to the document you need and generate it on demand."
            )

            doc_choice = st.selectbox(
                "Document to generate",
                ["DDP Quotation (RO-RO)", "DDP Quotation (Flat Rack)", "Document Handover Letter", "Tax Invoice", "Foreign Remittance"],
                key="more_doc_choice",
            )

            with st.form(key="more_doc_form"):
                st.markdown("**Buyer / Consignee** (used by all four documents)")
                m_consignee_name = st.text_input("Consignee / Buyer Name", key="more_consignee_name")
                m_consignee_address = st.text_input("Consignee / Buyer Address", key="more_consignee_address")

                extra: dict = {}

                if "DDP Quotation" in doc_choice:
                    extra["ddp_mode"] = "RORO" if "RO-RO" in doc_choice else "FR"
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
                with st.spinner("Injecting data and syncing to Supabase..."):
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
                        "DDP Quotation (RO-RO)": "ddp_quotation",
                        "DDP Quotation (Flat Rack)": "ddp_quotation",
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
                            st.success(f"Generated and synced: {Path(gen['file']).name}")
                            st.info("Open the **Documents (Cloud)** tab above (you may need to switch tabs and back) to download it.")
                    except Exception as e:
                        st.error(f"Generation failed: {e}")