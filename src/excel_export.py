import os
from pathlib import Path

# Import the existing generic Excel injector from your template engine
from template_engine import fill_xlsx

# Point to your master templates folder
TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "00_Masters" / "Templates" / "Common"

def fill_export_invoice(payload, output_path):
    """Generates the Commercial Invoice by injecting data into the WIP Excel template."""
    template_path = TEMPLATE_DIR / "EXPORT INVOICE_WIP.xlsx"
    
    if not template_path.exists():
        raise FileNotFoundError("Template Not Found: Ensure 'EXPORT INVOICE_WIP.xlsx' is in your Common templates folder.")
        
    # Replace {{placeholders}} and save the filled file
    return fill_xlsx(template_path, output_path, payload)

def fill_export_packing_list(payload, output_path):
    """Generates the Packing List by injecting data into the WIP Excel template."""
    template_path = TEMPLATE_DIR / "EXPORT PACKING LIST_WIP.xlsx"
    
    if not template_path.exists():
        raise FileNotFoundError("Template Not Found: Ensure 'EXPORT PACKING LIST_WIP.xlsx' is in your Common templates folder.")
        
    return fill_xlsx(template_path, output_path, payload)