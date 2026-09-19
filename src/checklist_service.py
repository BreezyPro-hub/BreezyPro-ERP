"""
Phase 2 — Interactive A/B/C/D checklist with persistent status.
Status is stored in each job folder as _Checklist_Status.json.
"""
from __future__ import annotations

import json
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional, Any

from country_rules import get_country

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


def _status_path(job_root: Path) -> Path:
    return Path(job_root) / "_Checklist_Status.json"


def load_checklist_status(job_root: str | Path) -> Dict[str, Any]:
    path = _status_path(Path(job_root))
    if path.exists():
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {
        "updated_at": None,
        "items": {},  # key: "A_PRE_SHIPMENT::1" -> {status, notes, updated_at}
    }


def save_checklist_status(job_root: str | Path, data: Dict[str, Any]) -> None:
    path = _status_path(Path(job_root))
    data["updated_at"] = datetime.now().isoformat()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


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
