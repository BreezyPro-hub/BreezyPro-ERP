"""
Phase 2 — Interactive A/B/C/D checklist with persistent status.
Updated: Status is now pushed/pulled directly to/from Supabase Storage JSON files.
"""
from __future__ import annotations

import os
import json
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional, Any

import streamlit as st
from supabase import create_client, Client
from country_rules import get_country

# --- Supabase Initialization ---
def get_supabase_client() -> Client:
    url = os.environ.get("SUPABASE_URL") or st.secrets.get("SUPABASE_URL", "")
    key = os.environ.get("SUPABASE_KEY") or st.secrets.get("SUPABASE_KEY", "")
    return create_client(url, key)

BUCKET_NAME = "breezypro-docs"

# Map rule phase keys → folder names used on disk
PHASE_KEY_TO_FOLDER = {
    "A_PRE_SHIPMENT": "A_Pre_Shipment",
    "B_SHIPMENT": "B_Shipment_Customs_Port",
    "C_POST_SHIPMENT": "C_Post_Shipment_Bank_Buyer",
    "D_BUYER_SIDE": "D_Buyer_Side_Verify",
}

PHASE_TITLES = {
    "A_PRE_SHIPMENT": "A. PRE-SHIPMENT (India side)",
    "B_SHIPMENT": "B. SHIPMENT (Customs & Port)",
    "C_POST_SHIPMENT": "C. POST-SHIPMENT (Bank & Buyer)",
    "D_BUYER_SIDE": "D. BUYER-SIDE (Importer — verify)",
}

STATUS_OPTIONS = ["Pending", "In Progress", "Done", "N/A"]

def sanitize(name: str) -> str:
    """Make safe folder names for URL paths."""
    return name.replace("/", "-").replace("\\", "-").replace(" ", "_").strip()

def _get_cloud_path(job_root: str | Path) -> str:
    """Extracts Entity/Country/Job from the local temp path to build the Supabase path"""
    # job_root looks like: .../BreezyPro_Jobs/Entity/Country/Job
    parts = Path(job_root).parts
    # Take the last 3 parts: Entity, Country, Job
    if len(parts) >= 3:
        entity = sanitize(parts[-3])
        country = sanitize(parts[-2])
        job = sanitize(parts[-1])
        return f"{entity}/{country}/{job}/_Checklist_Status.json"
    return "_Checklist_Status.json"

def load_checklist_status(job_root: str | Path) -> Dict[str, Any]:
    """Pulls the live checklist JSON directly from Supabase Storage."""
    supabase = get_supabase_client()
    cloud_path = _get_cloud_path(job_root)
    
    try:
        response = supabase.storage.from_(BUCKET_NAME).download(cloud_path)
        return json.loads(response.decode("utf-8"))
    except Exception as e:
        # If the file doesn't exist yet, return empty default
        return {
            "updated_at": None,
            "items": {},  # key: "A_PRE_SHIPMENT::1" -> {status, notes, updated_at}
        }

def save_checklist_status(job_root: str | Path, data: Dict[str, Any]) -> None:
    """Pushes the updated checklist JSON directly back to Supabase Storage."""
    supabase = get_supabase_client()
    cloud_path = _get_cloud_path(job_root)
    
    data["updated_at"] = datetime.now().isoformat()
    json_bytes = json.dumps(data, indent=2, ensure_ascii=False).encode('utf-8')
    
    try:
        supabase.storage.from_(BUCKET_NAME).upload(
            file=json_bytes,
            path=cloud_path,
            file_options={"upsert": "true", "content-type": "application/json"}
        )
    except Exception as e:
        print(f"Failed to sync checklist to cloud: {e}")

def item_key(phase_key: str, num: int | str) -> str:
    return f"{phase_key}::{num}"

def build_checklist_view(country: str, job_root: str | Path) -> Dict[str, Any]:
    """
    Merge country rules + saved status into a UI-ready structure.
    Returns:
      {
        country, complexity, ports, languages, key_risks,
        phases: [
          { key, title, folder, docs: [ {num, document, status, critical_notes, responsible, saved_status} ] },
          ...
        ],
        summary: { total, done, in_progress, pending, pct }
      }
    """
    rules = get_country(country)
    status_data = load_checklist_status(job_root)
    items = status_data.get("items") or {}

    if not rules:
        return {
            "country": country,
            "complexity": None,
            "ports": None,
            "languages": None,
            "key_risks": None,
            "phases": [],
            "summary": {"total": 0, "done": 0, "in_progress": 0, "pending": 0, "pct": 0},
        }

    phases_out = []
    total = done = in_progress = pending = 0

    for phase_key, title in PHASE_TITLES.items():
        docs_raw = rules.get("phases", {}).get(phase_key, [])
        docs_out = []
        for d in docs_raw:
            num = d.get("num", "")
            key = item_key(phase_key, num)
            saved = items.get(key, {})
            saved_status = saved.get("status") or "Pending"
            docs_out.append({
                "num": num,
                "document": d.get("document", ""),
                "critical_notes": d.get("critical_notes", ""),
                "responsible": d.get("responsible", ""),
                "rule_status": d.get("status", ""),
                "saved_status": saved_status,
                "saved_notes": saved.get("notes", ""),
                "key": key,
            })
            total += 1
            if saved_status == "Done":
                done += 1
            elif saved_status == "In Progress":
                in_progress += 1
            elif saved_status == "N/A":
                done += 1  # treat N/A as complete for progress
            else:
                pending += 1

        phases_out.append({
            "key": phase_key,
            "title": title,
            "folder": PHASE_KEY_TO_FOLDER.get(phase_key, phase_key),
            "docs": docs_out,
        })

    pct = int(round(100 * done / total)) if total else 0
    return {
        "country": country,
        "complexity": rules.get("documentation_complexity"),
        "ports": rules.get("main_ports"),
        "languages": rules.get("official_languages"),
        "key_risks": rules.get("key_risks"),
        "phases": phases_out,
        "summary": {
            "total": total,
            "done": done,
            "in_progress": in_progress,
            "pending": pending,
            "pct": pct,
        },
        "updated_at": status_data.get("updated_at"),
    }

def update_item_status(
    job_root: str | Path,
    phase_key: str,
    num: int | str,
    status: str,
    notes: str = "",
) -> Dict[str, Any]:
    data = load_checklist_status(job_root)
    if "items" not in data:
        data["items"] = {}
    key = item_key(phase_key, num)
    data["items"][key] = {
        "status": status if status in STATUS_OPTIONS else "Pending",
        "notes": notes or "",
        "updated_at": datetime.now().isoformat(),
    }
    save_checklist_status(job_root, data)
    return data

def bulk_set_phase_status(
    job_root: str | Path,
    phase_key: str,
    status: str,
    country: str,
) -> Dict[str, Any]:
    """Set all items in a phase to the same status."""
    rules = get_country(country)
    data = load_checklist_status(job_root)
    if "items" not in data:
        data["items"] = {}
    docs = (rules or {}).get("phases", {}).get(phase_key, [])
    now = datetime.now().isoformat()
    for d in docs:
        key = item_key(phase_key, d.get("num", ""))
        data["items"][key] = {
            "status": status if status in STATUS_OPTIONS else "Pending",
            "notes": data["items"].get(key, {}).get("notes", ""),
            "updated_at": now,
        }
    save_checklist_status(job_root, data)
    return data