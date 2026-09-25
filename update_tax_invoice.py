import openpyxl

file_path = "00_Masters/Templates/Common/Tax_Invoice_Template.xlsx"
wb = openpyxl.load_workbook(file_path)
ws = wb.active

# 1. Update Currency from USD to INR
for row in range(16, 27):
    ws[f'B{row}'] = "INR"
ws['B34'] = "INR"

# 2. Add Live Formulas & Number Formatting
for row in range(16, 27):
    # Set C and E to actual numerical zeros (0.00) so Excel formulas can calculate them
    ws[f'C{row}'] = 0.00
    ws[f'E{row}'] = 0.00
    
    # Auto-copy Charge Amount (C) to Invoice Amount (D)
    ws[f'D{row}'] = f"=C{row}"
    
    # Format cells to display decimals cleanly (e.g., 500.00)
    ws[f'C{row}'].number_format = '#,##0.00'
    ws[f'D{row}'].number_format = '#,##0.00'
    ws[f'E{row}'].number_format = '#,##0.00'

# 3. Update the Grand Total with an Auto-Sum Formula
ws['E28'] = "=SUM(D16:D26) + SUM(E16:E26)"
ws['E28'].number_format = '#,##0.00'

wb.save(file_path)
print("Success! Currency changed to INR and formulas added to Tax_Invoice_Template.xlsx")