"""
High-level document generation service.
Combines country rules, company masters, folder manager and template engine.
"""
from pathlib import Path
from typing import Dict, Any, Optional, List, Tuple
from datetime import datetime
import json

from folder_manager import create_job_folders, get_phase_path, PHASE_FOLDERS
from country_rules import get_country, list_countries
from template_engine import generate_document
from pdf_templates import render_invoice_pdf, render_packing_pdf

COMPANY_PATH = Path(__file__).resolve().parent.parent / "00_Masters" / "Company_Masters" / "companies.json"

def load_companies() -> Dict:
    with open(COMPANY_PATH, encoding="utf-8") as f:
        return json.load(f)

def build_payload(job: Dict[str, Any], entity: str) -> Dict[str, Any]:
    """Merge job data + company master into a flat-friendly payload for templates."""
    companies = load_companies()
    company = companies.get(entity, companies.get("BreezyPro"))

    fob = float(job.get("fob_value") or 0)
    freight = float(job.get("freight_cost") or 0)

    payload = {
        # company
        "company": company,
        "company.brand": company.get("brand"),
        "company.legal_name": company.get("legal_name"),
        "company.address": company.get("address"),
        "company.email": company.get("email"),
        "company.phone": company.get("phone"),
        "company.iec": company.get("iec"),
        "company.bank.name": company.get("bank", {}).get("name"),
        "company.bank.account_no": company.get("bank", {}).get("account_no"),
        "company.bank.ifsc": company.get("bank", {}).get("ifsc"),
        "company.bank.swift": company.get("bank", {}).get("swift"),
        "company.signatory_default": company.get("signatory_default"),

        # job core
        "job_number": job.get("job_number"),
        "job_date": str(job.get("job_date") or datetime.now().strftime("%d-%b-%Y")),
        "letter_date": datetime.now().strftime("%d %B %Y"),
        "entity": entity,
        "origin": job.get("origin") or "Thiruchengode, India",
        "pol": job.get("pol") or "Kamarajar / Ennore",
        "pod": job.get("pod") or "",
        "dest_country": job.get("dest_country") or job.get("country") or "",
        "transport_mode": job.get("transport_mode") or "Sea RO-RO",
        "incoterms": job.get("incoterms") or "CIF",
        "cargo_description": job.get("cargo_description") or job.get("commodity") or "Truck-mounted borehole drilling rigs and accessories",
        "hs_code": job.get("hs_code") or "8705.90",
        "package_type": job.get("package_type") or "Units",
        "gross_weight": job.get("gross_weight") or "25,000.0",
        "net_weight": job.get("net_weight") or "23,000.0",
        "cbm": job.get("cbm") or "81.1",
        "fob_value": f"{fob:,.2f}",
        "freight_cost": f"{freight:,.2f}",
        "invoice_total": f"{fob + freight:,.2f}",

        # optional buyer / BL fields (can be filled later)
        "consignee_name": job.get("consignee_name") or job.get("buyer_name") or "Global Import & Infrastructure Ltd.",
        "consignee_address": job.get("consignee_address") or "",
        "consignee_tax_id": job.get("consignee_tax_id") or "",
        "buyer_name": job.get("buyer_name") or "",
        "buyer_address": job.get("buyer_address") or "",
        "buyer_contact": job.get("buyer_contact") or "",
        "bl_number": job.get("bl_number") or "PENDING",
        "vessel_name": job.get("vessel_name") or "TBN",
    }
    return payload

def create_job_and_docs(
    entity: str,
    country: str,
    job_number: str,
    job_data: Dict[str, Any],
    docs_to_generate: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    1. Create folder tree
    2. Generate requested documents into the correct phase folders
    3. Return paths + checklist info
    """
    # Enrich job_data
    job_data = dict(job_data)
    job_data["job_number"] = job_number
    job_data["dest_country"] = country
    job_data["entity"] = entity

    root = create_job_folders(entity, country, job_number, meta=job_data)
    payload = build_payload(job_data, entity)

    # Default documents for Phase 1
    if docs_to_generate is None:
        docs_to_generate = [
            ("Commercial_Invoice.docx", "A_Pre_Shipment", "Commercial_Invoice"),
            ("Packing_List.docx", "A_Pre_Shipment", "Packing_List"),
            ("Covering_Letter.docx", "C_Post_Shipment_Bank_Buyer", "Covering_Letter"),
        ]

    generated = []
    for template_name, phase, base_name in docs_to_generate:
        try:
            phase_dir = get_phase_path(entity, country, job_number, phase)
            safe_job = job_number.replace("/", "-")
            base_fn = f"{base_name}_{safe_job}"

            # Always generate editable Word
            filled, _ = generate_document(
                template_name=template_name,
                data=payload,
                output_dir=phase_dir,
                base_filename=base_fn,
                also_pdf=False,  # we handle PDF ourselves for quality
            )

            pdf_path = None
            # High-quality PDF for the two core commercial docs
            if "Commercial_Invoice" in template_name:
                pdf_path = phase_dir / f"{base_fn}.pdf"
                render_invoice_pdf(payload, pdf_path)
            elif "Packing_List" in template_name:
                pdf_path = phase_dir / f"{base_fn}.pdf"
                render_packing_pdf(payload, pdf_path)
            else:
                # fallback simple conversion for covering letter etc.
                from template_engine import docx_to_pdf_simple
                if filled:
                    pdf_path = phase_dir / f"{base_fn}.pdf"
                    docx_to_pdf_simple(filled, pdf_path)

            generated.append({
                "template": template_name,
                "phase": phase,
                "docx": str(filled) if filled else None,
                "pdf": str(pdf_path) if pdf_path and pdf_path.exists() else None,
            })
        except Exception as e:
            generated.append({
                "template": template_name,
                "phase": phase,
                "error": str(e),
            })

    # Attach country checklist
    country_rules = get_country(country)

    return {
        "job_root": str(root),
        "generated": generated,
        "country_rules_summary": {
            "complexity": country_rules.get("documentation_complexity") if country_rules else None,
            "key_risks": country_rules.get("key_risks") if country_rules else None,
            "ports": country_rules.get("main_ports") if country_rules else None,
            "pre_shipment_count": len(country_rules["phases"]["A_PRE_SHIPMENT"]) if country_rules else 0,
        } if country_rules else None,
    }
