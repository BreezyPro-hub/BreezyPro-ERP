import os
from pathlib import Path
import openpyxl

# Point to your master templates folder
TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "00_Masters" / "Templates" / "Common"

def inject_common_data(ws, payload):
    """Injects the standard routing and compliance data into the exact cell coordinates."""
    # Header Info
    ws['D3'] = f"INVOICE NO & DATE: {payload.get('job_number', '')}\nDATE {payload.get('job_date', '')}"
    ws['G3'] = f"EXPORTER’S REF: {payload.get('job_number', '')}"
    
    # Shipper Info
    ws['A4'] = f"{payload.get('company.legal_name', '')}\n{payload.get('company.address', '')}"
    ws['G4'] = f"IEC NO: {payload.get('company.iec', '')}"
    ws['D6'] = f"OTHER’S REFERENCES GST NO: {payload.get('valuation_gstin', '')}"
    
    # Consignee & Routing Info
    ws['D10'] = f"PAYMENT TERMS: {payload.get('payment_terms', 'CIF')}"
    ws['A11'] = f"{payload.get('consignee_name', '')}\n{payload.get('consignee_address', '')}"
    
    ws['D12'] = f"COUNTRY OF ORIGIN OF GOODS: {payload.get('country_of_origin', 'INDIA')}"
    ws['G12'] = f"COUNTRY OF FINAL\nDESTINATION: {payload.get('dest_country', '')}"
    
    ws['A15'] = f"BY ROAD {payload.get('origin', '')} TO {payload.get('pol', '')}"
    ws['D15'] = f"{payload.get('place_of_receipt', '')}"
    
    ws['A16'] = f"VESSEL NAME: {payload.get('vessel_name', 'TBA')}"
    ws['D16'] = f"PORT OF LOADING: {payload.get('pol', '')}"
    
    ws['A18'] = f"PORT OF DISCHARGE: {payload.get('pod', '')}"
    ws['D18'] = f"FINAL DESTINATION: {payload.get('dest_country', '')}"
    
    # Cargo Info
    ws['B22'] = payload.get('cargo_description', '')
    ws['E22'] = f"{payload.get('qty', '1')} Units"
    ws['E25'] = f"HS CODE: {payload.get('hs_code', '')}"
    
    chassis = payload.get('chassis_number', '')
    engine = payload.get('engine_number', '')
    if chassis or engine:
        ws['B24'] = f"CHASSIS NUMBER: {chassis}\nENGINE NUMBER: {engine}"

def fill_export_invoice(payload, output_path):
    """Generates the Commercial Invoice via direct coordinate injection."""
    template_path = TEMPLATE_DIR / "EXPORT INVOICE_WIP.xlsx"
    
    if not template_path.exists():
        raise FileNotFoundError("EXPORT INVOICE_WIP.xlsx is missing from your Common templates folder.")
        
    wb = openpyxl.load_workbook(template_path)
    ws = wb.active
    
    # Inject routing data
    inject_common_data(ws, payload)
    
    # Inject financial data specific to Invoice
    ws['G23'] = payload.get('fob_value', '0.00')
    ws['H23'] = payload.get('invoice_total', '0.00')
    ws['H38'] = payload.get('invoice_total', '0.00')
    ws['E37'] = f"{payload.get('incoterms', 'CIF')} {payload.get('pod', '')} IN U.S. DOLLARS"
    
    # Save output
    wb.save(output_path)
    return output_path

def fill_export_packing_list(payload, output_path):
    """Generates the Packing List via direct coordinate injection."""
    template_path = TEMPLATE_DIR / "EXPORT PACKING LIST_WIP.xlsx"
    
    if not template_path.exists():
        raise FileNotFoundError("EXPORT PACKING LIST_WIP.xlsx is missing from your Common templates folder.")
        
    wb = openpyxl.load_workbook(template_path)
    ws = wb.active
    
    # Inject routing data
    inject_common_data(ws, payload)
    
    # Inject weight data specific to Packing List (overwriting where financials used to be)
    ws['G20'] = "GROSS WEIGHT"
    ws['H20'] = "NET WEIGHT"
    ws['G23'] = f"{payload.get('gross_weight', '0.0')} KGS"
    ws['H23'] = f"{payload.get('net_weight', '0.0')} KGS"
    ws['H38'] = f"{payload.get('net_weight', '0.0')} KGS"
    
    # Save output
    wb.save(output_path)
    return output_path