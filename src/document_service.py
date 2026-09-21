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
# excel_export / docx_export / letter_docs_export are imported lazily inside the
# functions that use them (below) rather than here at module top-level — these
# pull in openpyxl, python-docx, and num2words, which otherwise load on every
# app startup (including the login screen) even before anyone touches document
# generation. Deferring them means that cost is only paid the first time a job
# or document is actually generated.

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
        "insurance_cost": f"{float(job.get('insurance_cost') or 0):,.2f}",
        "invoice_total": f"{fob + freight + float(job.get('insurance_cost') or 0):,.2f}",
        "currency": job.get("currency") or "USD",
        "qty": job.get("qty") or "1 Unit Along With Accessories",
        "payment_terms": job.get("payment_terms") or job.get("incoterms") or "CIF",
        "delivery_terms": job.get("delivery_terms") or "",
        "country_of_origin": job.get("country_of_origin") or "INDIA",
        "place_of_receipt": job.get("place_of_receipt") or "TIRUCHENGODE, TN",
        "final_destination": job.get("final_destination") or job.get("pod") or "",
        "vessel_voyage": job.get("vessel_voyage") or job.get("vessel_name") or "",
        "dimensions": job.get("dimensions") or "",
        "dim_l": job.get("dim_l") or "",
        "dim_w": job.get("dim_w") or "",
        "dim_h": job.get("dim_h") or "",
        "lut_no": job.get("lut_no") or "",
        "amount_in_words": job.get("amount_in_words") or "",
        "line_item_notes": job.get("line_item_notes") or "",
        "fx_rate": job.get("fx_rate") or job.get("exchange_rate") or 109.80,
        "profit_margin_pct": job.get("profit_margin_pct") or 10,
        "purchase_chassis": job.get("purchase_chassis") or 0,
        "purchase_compressor": job.get("purchase_compressor") or 0,
        "purchase_fabrication": job.get("purchase_fabrication") or 0,
        "purchase_spares": job.get("purchase_spares") or 0,
        "chassis_number": job.get("chassis_number") or "",
        "engine_number": job.get("engine_number") or "",
        "valuation_exporter": job.get("valuation_exporter") or job.get("exporter_name") or "",
        "valuation_gstin": job.get("valuation_gstin") or "",
        "valuation_address": job.get("valuation_address") or "",
        "valuation_signatory": job.get("valuation_signatory") or "",
        "valuation_designation": job.get("valuation_designation") or "DIRECTOR",
        "valuation_tagline": job.get("valuation_tagline") or "",
        "valuation_phone": job.get("valuation_phone") or "",
        "valuation_email": job.get("valuation_email") or "",

        # optional buyer / BL fields (can be filled later)
        "consignee_name": job.get("consignee_name") or job.get("buyer_name") or "Consignee",
        "consignee_address": job.get("consignee_address") or "",
        "consignee_tax_id": job.get("consignee_tax_id") or "",
        "buyer_name": job.get("buyer_name") or "",
        "buyer_address": job.get("buyer_address") or "",
        "buyer_contact": job.get("buyer_contact") or "",
        "bl_number": job.get("bl_number") or "PENDING",
        "vessel_name": job.get("vessel_name") or "TBN",
    }
    # nested company keys used by pdf_templates._get
    payload["company"] = company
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
            ("Commercial_Invoice.docx", "A_Pre_Shipment", "Export_Invoice"),
            ("Packing_List.docx", "A_Pre_Shipment", "Export_Packing_List"),
            ("Export_Valuation_WIP.docx", "A_Pre_Shipment", "Export_Valuation"),
            ("Covering_Letter.docx", "C_Post_Shipment_Bank_Buyer", "Covering_Letter"),
        ]

    generated = []
    for template_name, phase, base_name in docs_to_generate:
        try:
            phase_dir = get_phase_path(entity, country, job_number, phase)
            safe_job = job_number.replace("/", "-")
            base_fn = f"{base_name}_{safe_job}"

            filled = None
            pdf_path = None
            # Export Invoice / Packing List → Excel (WIP format) + matching PDF
            if "Commercial_Invoice" in template_name or "Export_Invoice" in base_name:
                from excel_export import fill_export_invoice
                xlsx_path = phase_dir / f"{base_fn}.xlsx"
                filled = fill_export_invoice(payload, xlsx_path)
                pdf_path = phase_dir / f"{base_fn}.pdf"
                render_invoice_pdf(payload, pdf_path)
            elif "Packing_List" in template_name or "Export_Packing" in base_name:
                from excel_export import fill_export_packing_list
                xlsx_path = phase_dir / f"{base_fn}.xlsx"
                filled = fill_export_packing_list(payload, xlsx_path)
                pdf_path = phase_dir / f"{base_fn}.pdf"
                render_packing_pdf(payload, pdf_path)
            elif "Valuation" in template_name or "Valuation" in base_name:
                from valuation_export import generate_valuation_pack
                pack = generate_valuation_pack(payload, phase_dir, base_fn)
                filled = pack.get("xlsx") or pack.get("docx")
                pdf_path = Path(pack["pdf"]) if pack.get("pdf") else None
            elif "DDP_Quotation" in template_name or "DDP_Quotation" in base_name:
                from letter_docs_export import fill_ddp_quotation
                xlsx_path = phase_dir / f"{base_fn}.xlsx"
                mode = job_data.get("ddp_mode", "FR")
                filled, _unresolved = fill_ddp_quotation(payload, xlsx_path, mode=mode)
            elif "Document_Handover" in template_name or "Document_Handover" in base_name:
                from letter_docs_export import fill_document_handover
                xlsx_path = phase_dir / f"{base_fn}.xlsx"
                enclosures = job_data.get("vendor_enclosures")
                filled, _unresolved = fill_document_handover(payload, enclosures, xlsx_path)
            elif "Tax_Invoice" in template_name or "Tax_Invoice" in base_name:
                from letter_docs_export import fill_tax_invoice
                xlsx_path = phase_dir / f"{base_fn}.xlsx"
                service_lines = job_data.get("tax_invoice_service_lines")
                filled, _unresolved = fill_tax_invoice(payload, service_lines, xlsx_path)
            elif "Foreign_Remittance" in template_name or "Foreign_Remittance" in base_name:
                from letter_docs_export import fill_foreign_remittance
                xlsx_path = phase_dir / f"{base_fn}.xlsx"
                filled, _unresolved = fill_foreign_remittance(payload, xlsx_path)
            else:
                # Covering letter etc. still use Word templates
                filled, _ = generate_document(
                    template_name=template_name,
                    data=payload,
                    output_dir=phase_dir,
                    base_filename=base_fn,
                    also_pdf=False,
                )

            generated.append({
                "template": template_name,
                "phase": phase,
                "file": str(filled) if filled else None,
                "pdf": str(pdf_path) if pdf_path and Path(pdf_path).exists() else None,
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


def generate_optional_document(
    entity: str,
    country: str,
    job_number: str,
    job_data: Dict[str, Any],
    doc_type: str,
) -> Dict[str, Any]:
    """
    Generate a single on-demand document that isn't part of every job's default set —
    DDP Quotation (Pre-Shipment), Document Handover Letter, Tax Invoice, or Foreign
    Remittance letter (all Post-Shipment/Bank/Buyer). Intended to be called from the
    Export Document Generator tab rather than automatically for every job, since not
    every job needs a DDP quote or a foreign remittance letter.

    doc_type: one of "ddp_quotation", "document_handover", "tax_invoice", "foreign_remittance"
    """
    doc_map = {
        "ddp_quotation": ("DDP_Quotation.xlsx", "A_Pre_Shipment", "DDP_Quotation"),
        "document_handover": ("Document_Handover.xlsx", "C_Post_Shipment_Bank_Buyer", "Document_Handover"),
        "tax_invoice": ("Tax_Invoice.xlsx", "C_Post_Shipment_Bank_Buyer", "Tax_Invoice"),
        "foreign_remittance": ("Foreign_Remittance.xlsx", "C_Post_Shipment_Bank_Buyer", "Foreign_Remittance"),
    }
    if doc_type not in doc_map:
        raise ValueError(f"Unknown doc_type '{doc_type}'. Expected one of {list(doc_map)}.")

    return create_job_and_docs(
        entity=entity,
        country=country,
        job_number=job_number,
        job_data=job_data,
        docs_to_generate=[doc_map[doc_type]],
    )
