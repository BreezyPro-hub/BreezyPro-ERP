import os
from pathlib import Path
import openpyxl

# Base directory where all blank master templates are stored
TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "00_Masters" / "Templates" / "Common"

def _replace_placeholders(ws, mapping):
    """Scans every cell in a worksheet and replaces bracketed placeholders with dashboard data."""
    unresolved = []
    for row in ws.iter_rows():
        for cell in row:
            if cell.value and isinstance(cell.value, str):
                original_text = cell.value
                new_text = original_text
                
                # Check cell text against all our known payload mappings
                for key, val in mapping.items():
                    if key in new_text:
                        new_text = new_text.replace(key, str(val) if val is not None else "")
                
                # If the text changed, update the Excel cell
                if new_text != original_text:
                    cell.value = new_text
                    
                # Basic check for unresolved placeholders (leftover brackets)
                if "[" in str(cell.value) and "]" in str(cell.value):
                    unresolved.append(cell.value)
                    
    return unresolved

def _build_standard_mapping(payload):
    """Creates a generic mapping dictionary from the Streamlit dashboard payload."""
    return {
        "[BUYER NAME]": payload.get("buyer_name") or payload.get("consignee_name") or "",
        "[BUYER]": payload.get("buyer_name") or payload.get("consignee_name") or "",
        "[CONSIGNEE]": payload.get("consignee_name") or payload.get("buyer_name") or "",
        "[CONTACT NAME]": payload.get("buyer_contact") or "Management",
        "[JOB_NO]": payload.get("job_number", ""),
        "[DATE]": payload.get("letter_date", ""),
        "[QTY]": str(payload.get("qty", "1")),
        "[WEIGHT]": str(payload.get("gross_weight", "")),
        "[VOLUME]": str(payload.get("cbm", "")),
        "[POL]": payload.get("pol", ""),
        "[POD]": payload.get("pod", ""),
        "[VESSEL]": payload.get("vessel_name", ""),
        "[BL_NO]": payload.get("bl_number", ""),
        "[FOB_VALUE]": str(payload.get("fob_value", "")),
        "[FREIGHT]": str(payload.get("freight_cost", "")),
    }

def fill_ddp_quotation(payload, output_path, mode="FR"):
    """Injects data into the DDP Quotation Excel templates."""
    if mode == "RORO":
        template_path = TEMPLATE_DIR / "CLEAN_DDP_RORO_Template.xlsx"
    else:
        template_path = TEMPLATE_DIR / "CLEAN_DDP_FR_Template.xlsx"

    if not template_path.exists():
        raise FileNotFoundError(f"Missing DDP Template: Ensure {template_path.name} is saved inside 00_Masters/Templates/Common/")

    wb = openpyxl.load_workbook(template_path)
    mapping = _build_standard_mapping(payload)
    
    unresolved = []
    for sheet in wb.sheetnames:
        unresolved.extend(_replace_placeholders(wb[sheet], mapping))

    wb.save(output_path)
    return output_path, list(set(unresolved))

def fill_document_handover(payload, enclosures, output_path):
    """Injects data into the Document Handover Letter template."""
    template_path = TEMPLATE_DIR / "Document_Handover_Template.xlsx"
    
    if not template_path.exists():
        raise FileNotFoundError(f"Template Not Found: Please add 'Document_Handover_Template.xlsx' to your master templates folder.")
        
    wb = openpyxl.load_workbook(template_path)
    mapping = _build_standard_mapping(payload)
    
    # Handover specific field mappings
    mapping["[INSURANCE_POLICY]"] = payload.get("insurance_policy_no", "")
    mapping["[LEO_NO]"] = payload.get("leo_number", "")
    
    unresolved = []
    for sheet in wb.sheetnames:
        unresolved.extend(_replace_placeholders(wb[sheet], mapping))
        
    # Future enhancement: loop over 'enclosures' and inject rows dynamically here
        
    wb.save(output_path)
    return output_path, list(set(unresolved))

def fill_tax_invoice(payload, service_lines, output_path):
    """Injects data into the Tax Invoice template."""
    template_path = TEMPLATE_DIR / "Tax_Invoice_Template.xlsx"
    
    if not template_path.exists():
        raise FileNotFoundError(f"Template Not Found: Please add 'Tax_Invoice_Template.xlsx' to your master templates folder.")
        
    wb = openpyxl.load_workbook(template_path)
    mapping = _build_standard_mapping(payload)
    
    unresolved = []
    for sheet in wb.sheetnames:
        unresolved.extend(_replace_placeholders(wb[sheet], mapping))
        
    # Future enhancement: loop over 'service_lines' array to populate invoice billing rows dynamically
        
    wb.save(output_path)
    return output_path, list(set(unresolved))

def fill_foreign_remittance(payload, output_path):
    """Injects data into the Foreign Remittance template."""
    template_path = TEMPLATE_DIR / "Foreign_Remittance_Template.xlsx"
    
    if not template_path.exists():
        raise FileNotFoundError(f"Template Not Found: Please add 'Foreign_Remittance_Template.xlsx' to your master templates folder.")
        
    wb = openpyxl.load_workbook(template_path)
    mapping = _build_standard_mapping(payload)
    
    # Remittance specific field mappings
    mapping["[BENEFICIARY_NAME]"] = payload.get("beneficiary_name", "")
    mapping["[BENEFICIARY_ADDRESS]"] = payload.get("beneficiary_address", "")
    mapping["[BANK_NAME]"] = payload.get("beneficiary_bank_name", "")
    mapping["[ACCOUNT_NO]"] = payload.get("beneficiary_account_no", "")
    mapping["[SWIFT]"] = payload.get("beneficiary_swift", "")
    mapping["[REMIT_AMOUNT]"] = str(payload.get("remittance_amount", ""))
    mapping["[PURPOSE]"] = payload.get("remittance_purpose", "")
    
    unresolved = []
    for sheet in wb.sheetnames:
        unresolved.extend(_replace_placeholders(wb[sheet], mapping))
        
    wb.save(output_path)
    return output_path, list(set(unresolved))