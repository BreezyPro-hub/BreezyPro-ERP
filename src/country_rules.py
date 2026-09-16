"""
Load and query the 22-country compliance rules extracted from the master Excel.
"""
import json
from pathlib import Path
from typing import Dict, List, Optional

RULES_DIR = Path(__file__).resolve().parent.parent / "00_Masters" / "Country_Rules"

def load_all_countries() -> Dict:
    path = RULES_DIR / "ALL_COUNTRIES.json"
    with open(path, encoding="utf-8") as f:
        return json.load(f)

def get_country(country: str) -> Optional[Dict]:
    """Return rules for one country (case-insensitive, spaces ok)."""
    all_rules = load_all_countries()
    key = country.upper().replace("_", " ").strip()
    # Try exact then fuzzy
    if key in all_rules:
        return all_rules[key]
    for k in all_rules:
        if k.upper().replace("_", " ") == key:
            return all_rules[k]
    return None

def list_countries() -> List[str]:
    return sorted(load_all_countries().keys())

def get_phase_documents(country: str, phase: str) -> List[Dict]:
    """
    phase: 'A_PRE_SHIPMENT' | 'B_SHIPMENT' | 'C_POST_SHIPMENT' | 'D_BUYER_SIDE'
    """
    rules = get_country(country)
    if not rules:
        return []
    return rules["phases"].get(phase, [])

def get_mandatory_pre_shipment(country: str) -> List[str]:
    """Documents that must be present before shipping (high-risk countries)."""
    docs = get_phase_documents(country, "A_PRE_SHIPMENT")
    # Simple heuristic: anything mentioning SONCAP, Form M, CoC, PC, ACID etc.
    keywords = ["SONCAP", "Form M", "CoC", "PC", "ACID", "PVoC", "IDF", "COTECNA", "CNCA"]
    mandatory = []
    for d in docs:
        notes = (d.get("critical_notes") or "") + " " + (d.get("document") or "")
        if any(k.lower() in notes.lower() for k in keywords):
            mandatory.append(d["document"])
    return mandatory
