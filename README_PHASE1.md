# BreezyPro / ArkEx ERP – Phase 1 Complete (Integrated)

## What is ready

### Folder structure (solves chaos)
```
BreezyPro_ERP/
├── 00_Masters/
│   ├── Templates/Common/     ← Commercial_Invoice.docx, Packing_List.docx, Covering_Letter.docx, Proforma
│   ├── Templates/Remittance/ ← your FOREIGN_REMITTANCE template
│   ├── Country_Rules/        ← 22 countries as JSON
│   └── Company_Masters/      ← BreezyPro + ArkEx separate GST/bank/address
├── 01_Active_Jobs/
│   ├── BreezyPro/
│   └── ArkEx/
│       └── SOUTH_AFRICA/01RSAEXP-2026-27/
│           ├── A_Pre_Shipment/     ← Invoice + Packing (Word + PDF)
│           ├── B_Shipment_Customs_Port/
│           ├── C_Post_Shipment_Bank_Buyer/ ← Covering Letter
│           ├── D_Buyer_Side_Verify/
│           ├── _Job_Meta.json
│           └── _Checklist_Status.json
└── 02_Archived/
```

### 22 countries with full A/B/C/D checklists
NIGERIA, GHANA, IVORY COAST, KENYA, TANZANIA, UGANDA, ZAMBIA,
ANGOLA, CAMEROON, EGYPT, SOUTH AFRICA, ZIMBABWE, DRC,
SENEGAL, GUINEA, MOROCCO, ALGERIA, ETHIOPIA, MOZAMBIQUE,
BENIN, MALI, BURKINA FASO

### Document generation
- Editable **Word (.docx)** templates with `{{placeholders}}`
- **Professional PDF** output (ReportLab) for Invoice + Packing List
- Covering Letter (Word + simple PDF)
- Your Proforma + Remittance Excel templates ready to fill

### Integrated Streamlit app
`BreezyPro_Integrated.py` — your original app + Phase 1:

1. **Dispatch tab** — all 22 countries, on Save → DB + auto-create folders + generate docs
2. **Ledger tab** — unchanged
3. **Export Document Generator** — original HTML preview still works
4. **NEW: Job Workspace & Checklist** — browse jobs, download PDFs, see full A/B/C/D checklist

## How to run

```bash
cd BreezyPro_ERP
pip install -r requirements.txt   # streamlit, python-docx, openpyxl, reportlab, ...
streamlit run BreezyPro_Integrated.py
```

Login password remains: `admin123`

## Next recommended steps
1. Fill real GSTIN / PAN / IEC in `00_Masters/Company_Masters/companies.json`
2. Drop more of your templates into `00_Masters/Templates/` (use `{{job_number}}` etc.)
3. Optional: mount Google Drive as the `01_Active_Jobs` folder for cloud access
4. Phase 2: interactive checklist status toggles + more document types (Shipment Advice, BL draft, remittance pack auto-fill)
