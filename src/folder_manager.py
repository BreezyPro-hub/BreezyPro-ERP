"""
Folder Manager - Auto-creates the Entity → Country → Job → Phase structure.
Works on local filesystem (Phase 1). Google Drive can be added later.
"""
from pathlib import Path
import json
from datetime import datetime
from typing import Optional

BASE = Path(__file__).resolve().parent.parent  # BreezyPro_ERP/

PHASE_FOLDERS = [
    "A_Pre_Shipment",
    "B_Shipment_Customs_Port",
    "C_Post_Shipment_Bank_Buyer",
    "D_Buyer_Side_Verify",
]

def sanitize(name: str) -> str:
    """Make safe folder names."""
    return name.replace("/", "-").replace("\\", "-").replace(" ", "_").strip()

def get_job_root(entity: str, country: str, job_number: str) -> Path:
    entity = sanitize(entity)
    country = sanitize(country)
    job = sanitize(job_number)
    return BASE / "01_Active_Jobs" / entity / country / job

def create_job_folders(entity: str, country: str, job_number: str, meta: Optional[dict] = None) -> Path:
    """
    Create the full folder tree for a job and write _Job_Meta.json.
    Returns the job root path.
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
        "folder_path": str(root),
        "phases": PHASE_FOLDERS,
    })
    with open(root / "_Job_Meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)

    # Empty checklist status placeholder
    checklist = {"A_Pre_Shipment": {}, "B_Shipment_Customs_Port": {},
                 "C_Post_Shipment_Bank_Buyer": {}, "D_Buyer_Side_Verify": {}}
    with open(root / "_Checklist_Status.json", "w", encoding="utf-8") as f:
        json.dump(checklist, f, indent=2)

    return root

def get_phase_path(entity: str, country: str, job_number: str, phase: str) -> Path:
    """phase should be one of PHASE_FOLDERS."""
    return get_job_root(entity, country, job_number) / phase

def list_jobs(entity: Optional[str] = None) -> list:
    """Return list of existing job folders."""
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
                        jobs.append({
                            "entity": ent,
                            "country": country_dir.name,
                            "job_number": job_dir.name,
                            "path": str(job_dir)
                        })
    return jobs
