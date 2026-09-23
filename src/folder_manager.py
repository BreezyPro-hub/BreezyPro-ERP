"""
Folder Manager - Auto-creates the Entity → Country → Job → Phase structure.
Updated for Phase 2: Bypasses ephemeral local storage and syncs to Supabase S3.
"""
import mimetypes
import os
import tempfile
import json
from pathlib import Path
from datetime import datetime
import streamlit as st
from supabase import create_client, Client

# --- Supabase Initialization ---
def get_supabase_client() -> Client:
    url = os.environ.get("SUPABASE_URL") or st.secrets.get("SUPABASE_URL", "")
    key = os.environ.get("SUPABASE_KEY") or st.secrets.get("SUPABASE_KEY", "")
    return create_client(url, key)

BUCKET_NAME = "breezypro-docs"

# Switch from Streamlit's app directory to a true temporary directory
BASE = Path(tempfile.gettempdir()) / "BreezyPro_Jobs"

PHASE_FOLDERS = [
    "A_Pre_Shipment",
    "B_Shipment_Customs_Port",
    "C_Post_Shipment_Bank_Buyer",
    "D_Buyer_Side_Verify",
]

def sanitize(name: str) -> str:
    """Make safe folder names for URL paths."""
    return name.replace("/", "-").replace("\\", "-").replace(" ", "_").strip()

def get_job_root(entity: str, country: str, job_number: str) -> Path:
    return BASE / sanitize(entity) / sanitize(country) / sanitize(job_number)

def upload_to_cloud(local_path: Path, entity: str, country: str, job_number: str, phase: str):
    """Uploads a local file to Supabase with the correct file type tags."""
    supabase = get_supabase_client()
    
    safe_entity = sanitize(entity)
    safe_country = sanitize(country)
    safe_job = sanitize(job_number)
    file_name = local_path.name
    
    cloud_path = f"{safe_entity}/{safe_country}/{safe_job}/{phase}/{file_name}"
    
    # 1. Identify if it is a PDF, Excel, or Word file
    content_type, _ = mimetypes.guess_type(str(local_path))
    if not content_type:
        content_type = "application/octet-stream"
        
    # 2. Upload with the strict content-type tag attached
    try:
        with open(local_path, "rb") as f:
            supabase.storage.from_("breezypro-docs").upload(
                file=f,
                path=cloud_path,
                file_options={"upsert": "true", "content-type": content_type}
            )
    except Exception as e:
        print(f"Failed to upload {file_name}: {e}")

def create_job_folders(entity: str, country: str, job_number: str, meta: dict = None) -> Path:
    """
    Creates temp folders for Python engines to write to, 
    and instantly syncs the metadata and checklists to Supabase.
    """
    root = get_job_root(entity, country, job_number)
    root.mkdir(parents=True, exist_ok=True)

    for phase in PHASE_FOLDERS:
        (root / phase).mkdir(exist_ok=True)

    meta = meta or {}
    meta.update({
        "entity": entity,
        "country": country,
        "job_number": job_number,
        "created_at": datetime.now().isoformat(),
        "phases": PHASE_FOLDERS,
    })
    
    meta_path = root / "_Job_Meta.json"
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)

    checklist = {p: {} for p in PHASE_FOLDERS}
    check_path = root / "_Checklist_Status.json"
    with open(check_path, "w", encoding="utf-8") as f:
        json.dump(checklist, f, indent=2)

    # Push structural JSON files to cloud so the UI knows this job exists
    upload_to_cloud(meta_path, entity, country, job_number)
    upload_to_cloud(check_path, entity, country, job_number)

    return root

def get_phase_path(entity: str, country: str, job_number: str, phase: str) -> Path:
    """phase should be one of PHASE_FOLDERS."""
    return get_job_root(entity, country, job_number) / phase

def list_jobs(entity: str = None) -> list:
    """
    Scans the Supabase bucket to find active jobs instead of looking locally.
    This ensures jobs survive Streamlit server reboots.
    """
    supabase = get_supabase_client()
    jobs = []
    
    try:
        # Step 1: List Entities
        entities = supabase.storage.from_(BUCKET_NAME).list()
        if not entities: return jobs
        
        valid_ents = [e["name"] for e in entities if e["name"] and not e["name"].startswith(".")]
        if entity and entity in valid_ents:
            valid_ents = [entity]
            
        for ent in valid_ents:
            # Step 2: List Countries inside Entity
            countries = supabase.storage.from_(BUCKET_NAME).list(path=ent)
            for cntry in countries:
                if cntry["name"].startswith("."): continue
                
                # Step 3: List Jobs inside Country
                job_folders = supabase.storage.from_(BUCKET_NAME).list(path=f"{ent}/{cntry['name']}")
                for job in job_folders:
                    if job["name"].startswith("."): continue
                    
                    cloud_prefix = f"{ent}/{cntry['name']}/{job['name']}"
                    local_temp = get_job_root(ent, cntry['name'], job['name'])
                    
                    jobs.append({
                        "entity": ent,
                        "country": cntry["name"].replace("_", " "),
                        "job_number": job["name"].replace("-", "/"), # De-sanitize for dashboard
                        "path": str(local_temp),
                        "cloud_path": cloud_prefix
                    })
    except Exception as e:
        print(f"Cloud sync error: {e}")
        
    return jobs