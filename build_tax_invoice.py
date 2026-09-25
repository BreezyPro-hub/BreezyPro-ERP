import openpyxl
from openpyxl.styles import Font, Alignment, Border, Side, PatternFill
import os

# Target directory for your master templates
target_dir = "00_Masters/Templates/Common"
os.makedirs(target_dir, exist_ok=True)

wb = openpyxl.Workbook()
ws = wb.active
ws.title = "TAX INVOICE"

# --- 1. Define CEVA-style Formatting ---
font_title = Font(name="Arial", size=18, bold=True)
font_bold = Font(name="Arial", size=10, bold=True)
font_normal = Font(name="Arial", size=10)
font_small = Font(name="Arial", size=8)
font_small_bold = Font(name="Arial", size=8, bold=True)

fill_grey = PatternFill(start_color="E0E0E0", end_color="E0E0E0", fill_type="solid")

align_left = Alignment(horizontal="left", vertical="center", wrap_text=True)
align_center = Alignment(horizontal="center", vertical="center", wrap_text=True)
align_right = Alignment(horizontal="right", vertical="center")

thin_border = Border(left=Side(style='thin'), right=Side(style='thin'), top=Side(style='thin'), bottom=Side(style='thin'))
top_bottom_border = Border(top=Side(style='thin'), bottom=Side(style='thin'))

# Set specific column widths to match the PDF layout
ws.column_dimensions['A'].width = 38
ws.column_dimensions['B'].width = 16
ws.column_dimensions['C'].width = 22
ws.column_dimensions['D'].width = 22
ws.column_dimensions['E'].width = 16

# --- 2. Header Section ---
ws['A1'] = "TAX INVOICE"
ws['A1'].font = font_title

ws['A3'] = "INVOICE TO"
ws['A3'].font = font_bold
ws['A4'] = "[BUYER NAME]"
ws['A5'] = "[BUYER ADDRESS]"
for r in range(3, 6): 
    ws[f'A{r}'].alignment = align_left

ws['D1'] = "BREEZYPRO LOGISTICS PTY LTD"
ws['D1'].font = font_bold
ws['D2'] = "Ridgeside Office Park\nUmhlanga Rocks, South Africa"
ws['D2'].alignment = align_left
ws['D2'].font = font_normal

ws['D4'] = "INVOICE NUMBER:"
ws['E4'] = "[JOB_NO]"
ws['D5'] = "INVOICE DATE:"
ws['E5'] = "[DATE]"
ws['D6'] = "BREEZYPRO REF:"
ws['E6'] = "[JOB_NO]"
for r in range(4, 7):
    ws[f'D{r}'].font = font_bold
    ws[f'E{r}'].alignment = align_right

# --- 3. Shipping Details Box ---
def style_box(row, is_header):
    for col in ['A', 'B', 'C', 'D', 'E']:
        cell = ws[f'{col}{row}']
        cell.border = thin_border
        if is_header:
            cell.fill = fill_grey
            cell.font = font_small_bold
        else:
            cell.font = font_small
            cell.alignment = align_left

# Row 8-9: Shipper / POL
ws['A8'], ws['B8'], ws['C8'], ws['D8'], ws['E8'] = "SHIPPER NAME", "HAWB/HBL", "CARRIER/VESSEL", "ORIGIN PORT", "DEPARTURE DATE"
style_box(8, True)
ws['A9'], ws['B9'], ws['C9'], ws['D9'], ws['E9'] = "BreezyPro Exports", "[BL_NO]", "[VESSEL]", "[POL]", "[DATE]"
style_box(9, False)

# Row 10-11: Consignee / POD
ws['A10'], ws['B10'], ws['C10'], ws['D10'], ws['E10'] = "CONSIGNEE NAME", "MAWB/MBL", "FLIGHT/VOYAGE", "DESTINATION PORT", "ARRIVAL DATE"
style_box(10, True)
ws['A11'], ws['B11'], ws['C11'], ws['D11'], ws['E11'] = "[CONSIGNEE]", "TBA", "TBA", "[POD]", "TBA"
style_box(11, False)

# Row 12-13: Weights / Volumes
ws['A12'], ws['B12'], ws['C12'], ws['D12'], ws['E12'] = "PIECES", "ACTUAL WEIGHT", "CHARGEABLE WEIGHT", "VOLUME", ""
style_box(12, True)
ws['A13'], ws['B13'], ws['C13'], ws['D13'], ws['E13'] = "[QTY]", "[WEIGHT] KG", "[WEIGHT] KG", "[VOLUME] CBM", ""
style_box(13, False)

# --- 4. Charges Table ---
headers = ["DESCRIPTION OF CHARGES", "CURRENCY", "CHARGE AMOUNT", "INVOICE AMOUNT", "VAT AMOUNT"]
for i, h in enumerate(headers):
    col = chr(65 + i)
    ws[f'{col}15'] = h
    ws[f'{col}15'].font = font_bold
    ws[f'{col}15'].fill = fill_grey
    ws[f'{col}15'].border = top_bottom_border
    ws[f'{col}15'].alignment = align_center

# Replicating the exact line items from the PDF
charges = [
    "TUGMASTER IN PORT", "TRANSFER FROM MAFI", "CARTAGE", "NAVIS FEE", 
    "CARGO DUES", "TERMINAL HANDLING", "SAPO", "SHIPPING LINE FEE", 
    "DOCUMENTATION", "HANDLING", "OCEAN FREIGHT"
]

for i, charge in enumerate(charges):
    row = 16 + i
    ws[f'A{row}'] = charge
    ws[f'B{row}'] = "USD"
    for col in ['C', 'D']:
        ws[f'{col}{row}'] = "0.00"
        ws[f'{col}{row}'].alignment = align_right
    ws[f'E{row}'] = "0.00"
    ws[f'E{row}'].alignment = align_right

# --- 5. Summary & Footer ---
ws['C28'] = "TAX SUMMARY DESCRIPTION"
ws['C28'].font = font_bold
ws['D28'] = "TOTAL IN OUR FAVOUR:"
ws['D28'].font = font_bold
ws['D28'].alignment = align_right
ws['E28'] = "[FOB_VALUE]"
ws['E28'].font = font_bold
ws['E28'].alignment = align_right

ws['A30'] = "PAYMENT TERMS:"
ws['A30'].font = font_bold
ws['A31'] = "PAYMENT WITHIN 1 DAYS"
ws['A31'].font = font_normal

ws['A33'] = "Bank Details:"
ws['A33'].font = font_bold
ws['A34'] = "Standard Bank"
ws['A35'] = "Johannesburg"
ws['A36'] = "CODE: 051001"

ws['B34'] = "USD"
ws['B35'] = "ACC: 000997005"
ws['B36'] = "SWIFT: SBZAZAJJ"

ws.page_setup.fitToWidth = 1

# Save directly to your templates folder
file_path = f"{target_dir}/Tax_Invoice_Template.xlsx"
wb.save(file_path)
print(f"Success! Exact PDF layout saved to {file_path}")