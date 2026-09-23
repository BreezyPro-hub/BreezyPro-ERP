"""
Folder Manager - Auto-creates the Entity → Country → Job → Phase structure.
Works on local filesystem (Phase 1). Google Drive can be added later.
"""
from pathlib import Path
import json
import os
import mimetypes
from datetime import datetime
from typing import Optional
import streamlit as st
from supabase import create_client, Client

BASE = Path(__file__).resolve().parent.parent  # BreezyPro_ERP/

PHASE_FOLDERS = [
    "A_Pre_Shipment",
    "B_Shipment_Customs_Port",
    "C_Post_Shipment_Bank_Buyer",
    "D_Buyer_Side_Verify",
]

def get_supabase_client() -> Client:
    url = os.environ.get("SUPABASE_URL") or st.secrets.get("SUPABASE_URL", "")
    key = os.environ.get("SUPABASE_KEY") or st.secrets.get("SUPABASE_KEY", "")
    return create_client(url, key)

def sanitize(name: str) -> str:
    """Make safe folder names."""
    return name.replace("/", "-").replace("\\", "-").replace(" ", "_").strip()

def get_job_root(entity: str, country: str, job_number: str) -> Path:
    entity = sanitize(entity)
    country = sanitize(country)
    job = sanitize(job_number)
    return BASE / "01_Active_Jobs" / entity / country / job

def create_job_folders(entity: str, country: str, job_number: str, meta: Optional[dict] = None) -> Path:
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
        "folder_path": str(root),
        "phases": PHASE_FOLDERS,
    })
    with open(root / "_Job_Meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)
    checklist = {"A_Pre_Shipment": {}, "B_Shipment_Customs_Port": {},
                 "C_Post_Shipment_Bank_Buyer": {}, "D_Buyer_Side_Verify": {}}
    with open(root / "_Checklist_Status.json", "w", encoding="utf-8") as f:
        json.dump(checklist, f, indent=2)
    return root

def get_phase_path(entity: str, country: str, job_number: str, phase: str) -> Path:
    return get_job_root(entity, country, job_number) / phase

def list_jobs(entity: Optional[str] = None) -> list:
    jobs = []
    base = BASE / "01_Active_Jobs"
    entities = [entity] if entity else ["BreezyPro", "ArkEx"]
    for ent in entities:
        ent_path = base / ent
        if not ent_path.exists():
            continue
        for country_dir in ent_path.iterdir():
            if country_dir.is_dir():
                for job_dir in country_dir.iterdir():
                    if job_dir.is_dir() and (job_dir / "_Job_Meta.json").exists():
                        safe_ent = sanitize(ent)
                        safe_country = sanitize(country_dir.name)
                        safe_job = sanitize(job_dir.name)
                        jobs.append({
                            "entity": ent,
                            "country": country_dir.name,
                            "job_number": job_dir.name,
                            "path": str(job_dir),
                            "cloud_path": f"{safe_ent}/{safe_country}/{safe_job}"
                        })
    return jobs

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