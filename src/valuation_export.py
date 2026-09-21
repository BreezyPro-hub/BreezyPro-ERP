"""
DECLARATION OF EXPORT VALUATION
- Excel (A4, formulas) = working file
- Word  = signed declaration (from Export_Valuation_WIP.docx)
- PDF   = A4 print
"""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Dict

from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, Border, Side, PatternFill, NamedStyle
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.page import PageMargins
from docx import Document
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT, TA_JUSTIFY

TEMPLATES = Path(__file__).resolve().parent.parent / "00_Masters" / "Templates" / "Common"
VALUATION_DOCX = TEMPLATES / "Export_Valuation_WIP.docx"

THIN = Border(
    left=Side(style="thin", color="333333"),
    right=Side(style="thin", color="333333"),
    top=Side(style="thin", color="333333"),
    bottom=Side(style="thin", color="333333"),
)
HEAD_FILL = PatternFill("solid", fgColor="1F4E79")
HEAD_FONT = Font(name="Calibri", bold=True, color="FFFFFF", size=10)
TITLE_FONT = Font(name="Calibri", bold=True, size=16, color="1F4E79")
BOLD = Font(name="Calibri", bold=True, size=10)
NORM = Font(name="Calibri", size=10)
SMALL = Font(name="Calibri", size=8)
INR = Font(name="Calibri", size=10)


def _g(data: Dict, *keys, default="") -> str:
    for k in keys:
        if k in data and data[k] is not None and str(data[k]).strip() != "":
            return str(data[k])
        if k.startswith("company.") and isinstance(data.get("company"), dict):
            cur = data["company"]
            for p in k.split(".")[1:]:
                if isinstance(cur, dict) and p in cur:
                    cur = cur[p]
                else:
                    cur = None
                    break
            if cur is not None and str(cur).strip() != "":
                return str(cur)
    return default


def _n(val, default=0.0) -> float:
    try:
        return float(str(val).replace(",", "").replace("₹", "").replace("€", "").replace("$", "").replace("\u200e", "").strip() or 0)
    except Exception:
        return default


def _inr(n: float) -> str:
    return f"₹ {n:,.2f}"


def _fxsym(n: float, cur: str) -> str:
    if (cur or "").upper() in ("EUR", "EURO", "€"):
        return f"€ {n:,.2f}"
    if (cur or "").upper() in ("USD", "US$", "$"):
        return f"$ {n:,.2f}"
    return f"{cur} {n:,.2f}"


def compute_valuation(data: Dict[str, Any]) -> Dict[str, Any]:
    fx = _n(_g(data, "fx_rate", "exchange_rate", default="109.80"), 109.80)
    margin_pct = _n(_g(data, "profit_margin_pct", default="10"), 10.0)
    fob = _n(_g(data, "fob_value", default="0"))
    freight = _n(_g(data, "freight_cost", default="0"))
    insurance = _n(_g(data, "insurance_cost", default="0"))
    cif = fob + freight + insurance
    currency = _g(data, "currency", default="USD") or "USD"

    chassis = _n(_g(data, "purchase_chassis", default="0"))
    compressor = _n(_g(data, "purchase_compressor", default="0"))
    fabrication = _n(_g(data, "purchase_fabrication", default="0"))
    spares = _n(_g(data, "purchase_spares", default="0"))
    freight_inr = freight * fx
    insurance_inr = insurance * fx
    purchases = chassis + compressor + fabrication + spares
    subtotal = purchases + freight_inr + insurance_inr
    margin = round(subtotal * margin_pct / 100.0, 2)
    export_inr = round(cif * fx, 2) if cif else round(subtotal + margin, 2)

    exporter = _g(data, "valuation_exporter", "exporter_name", "company.legal_name", default="EXPORTER")
    gstin = _g(data, "valuation_gstin", "company.gstin", default="")
    address = _g(data, "valuation_address", "company.address", default="")
    phone = _g(data, "valuation_phone", "company.phone", default="")
    email = _g(data, "valuation_email", "company.email", default="")
    tagline = _g(data, "valuation_tagline", default="")
    signatory = _g(data, "valuation_signatory", "company.signatory_default", default="Authorized Signatory")
    designation = _g(data, "valuation_designation", default="DIRECTOR")
    place = _g(data, "origin", default="Tiruchengode, Namakkal")
    job = _g(data, "job_number")
    date = _g(data, "job_date")
    cargo = _g(data, "cargo_description", default="Water Borehole Drilling Rig Truck")
    pod = _g(data, "pod", default="")
    dest = _g(data, "dest_country", default="")
    chassis_no = _g(data, "chassis_number", default="")
    engine_no = _g(data, "engine_number", default="")
    notes = _g(data, "line_item_notes", default="")

    particulars_1 = cargo
    if chassis_no:
        particulars_1 += f"\nTRUCK CHASSIS NUMBER: {chassis_no}"
    if engine_no:
        particulars_1 += f"\nENGINE NUMBER: {engine_no}"
    if notes:
        particulars_1 += f"\n{notes}"
    particulars_1 += f"\nEXPORT VALUE CIF {pod or dest}  TOTAL IN {currency} {cif:,.2f}"

    return {
        "fx": fx,
        "margin_pct": margin_pct,
        "fob": fob,
        "freight": freight,
        "insurance": insurance,
        "cif": cif,
        "currency": currency,
        "chassis": chassis,
        "compressor": compressor,
        "fabrication": fabrication,
        "spares": spares,
        "freight_inr": freight_inr,
        "insurance_inr": insurance_inr,
        "purchases": purchases,
        "subtotal": subtotal,
        "margin": margin,
        "export_inr": export_inr,
        "exporter": exporter,
        "gstin": gstin,
        "address": address,
        "phone": phone,
        "email": email,
        "tagline": tagline,
        "signatory": signatory,
        "designation": designation,
        "place": place,
        "job": job,
        "date": date,
        "cargo": cargo,
        "pod": pod,
        "dest": dest,
        "particulars_1": particulars_1,
        "p_chassis": _g(data, "purchase_chassis_desc", default="PURCHASE OF SKD CHASSIS"),
        "p_compressor": _g(data, "purchase_compressor_desc", default="PURCHASE OF COMPRESSOR"),
        "p_fabrication": _g(data, "purchase_fabrication_desc", default="PURCHASE OF RIG MOUNTING / FABRICATION / HYDRAULICS"),
        "p_spares": _g(data, "purchase_spares_desc", default="PURCHASE OF ENGINE ASSEMBLY AND TRUCK SPARES"),
    }


def _a4(ws) -> None:
    ws.page_setup.paperSize = getattr(ws, "PAPERSIZE_A4", 9)
    ws.page_setup.orientation = "portrait"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1
    ws.page_setup.fitToPage = True
    ws.page_margins = PageMargins(left=0.45, right=0.45, top=0.5, bottom=0.5)
    ws.print_title_rows = "1:8"
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def fill_valuation_excel(data: Dict[str, Any], out_path: Path) -> Path:
    v = compute_valuation(data)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "Export Valuation"

    ws.merge_cells("A1:D1")
    ws["A1"] = f"GSTIN: {v['gstin']}" if v["gstin"] else "GSTIN: "
    ws["A1"].font = SMALL
    ws.merge_cells("A2:D2")
    ws["A2"] = v["exporter"]
    ws["A2"].font = TITLE_FONT
    ws["A2"].alignment = Alignment(horizontal="center")
    ws.merge_cells("A3:D3")
    ws["A3"] = v["tagline"] or "DECLARATION OF EXPORT VALUATION"
    ws["A3"].font = Font(name="Calibri", italic=True, size=10)
    ws["A3"].alignment = Alignment(horizontal="center")
    ws.merge_cells("A4:D4")
    ws["A4"] = v["address"]
    ws["A4"].font = SMALL
    ws["A4"].alignment = Alignment(horizontal="center", wrap_text=True)
    ws.merge_cells("A5:D5")
    ws["A5"] = "  ".join(x for x in [v["phone"] and f"Contact: {v['phone']}", v["email"] and f"e-Mail: {v['email']}"] if x)
    ws["A5"].font = SMALL
    ws["A5"].alignment = Alignment(horizontal="center")
    ws.merge_cells("A7:D7")
    ws["A7"] = "DECLARATION OF EXPORT VALUATION"
    ws["A7"].font = Font(name="Calibri", bold=True, size=14)
    ws["A7"].alignment = Alignment(horizontal="center")

    headers = ["SL#", "PARTICULARS", "PURCHASE COST (INR)", "EXPORT VALUE IN INR"]
    for col, h in enumerate(headers, 1):
        cell = ws.cell(9, col, h)
        cell.font = HEAD_FONT
        cell.fill = HEAD_FILL
        cell.alignment = Alignment(horizontal="center", wrap_text=True)
        cell.border = THIN

    wrap = Alignment(wrap_text=True, vertical="top")
    right = Alignment(horizontal="right", vertical="top")

    def row(r, sl, particular, purchase_cell, export_cell, height=36):
        ws.cell(r, 1, sl).font = BOLD
        ws.cell(r, 1).alignment = Alignment(horizontal="center", vertical="top")
        ws.cell(r, 2, particular).alignment = wrap
        ws.cell(r, 2).font = NORM
        if isinstance(purchase_cell, str) and purchase_cell.startswith("="):
            ws.cell(r, 3, purchase_cell)
        else:
            ws.cell(r, 3, purchase_cell)
        if isinstance(export_cell, str) and str(export_cell).startswith("="):
            ws.cell(r, 4, export_cell)
        else:
            ws.cell(r, 4, export_cell)
        for c in range(1, 5):
            ws.cell(r, c).border = THIN
            if c >= 3:
                ws.cell(r, c).number_format = '₹ #,##0.00'
                ws.cell(r, c).alignment = right
        ws.row_dimensions[r].height = height

    # Inputs (hidden-ish working area to the right for formulas)
    ws["F1"] = "FX RATE"
    ws["G1"] = v["fx"]
    ws["F2"] = "MARGIN %"
    ws["G2"] = v["margin_pct"]
    ws["F3"] = "FOB FX"
    ws["G3"] = v["fob"]
    ws["F4"] = "FREIGHT FX"
    ws["G4"] = v["freight"]
    ws["F5"] = "INSURANCE FX"
    ws["G5"] = v["insurance"]
    ws["F6"] = "CIF FX"
    ws["G6"] = "=G3+G4+G5"
    ws["F8"] = "CHASSIS INR"
    ws["G8"] = v["chassis"]
    ws["F9"] = "COMPRESSOR INR"
    ws["G9"] = v["compressor"]
    ws["F10"] = "FABRICATION INR"
    ws["G10"] = v["fabrication"]
    ws["F11"] = "SPARES INR"
    ws["G11"] = v["spares"]
    ws["G1"].number_format = "0.00"
    for r in range(3, 12):
        ws.cell(r, 7).number_format = '#,##0.00'

    row(10, 1, v["particulars_1"], None, "=G6*G1", height=90)
    row(11, 2, v["p_chassis"], "=G8", None)
    row(12, 3, v["p_compressor"], "=G9", None)
    row(13, 4, v["p_fabrication"], "=G10", None)
    row(14, 5, v["p_spares"], "=G11", None, height=48)
    row(15, "5A", f"FREIGHT TO {v['pod'] or v['dest'] or 'DESTINATION'}  ({v['currency']} — edit G4)", "=G4*G1", f"EX CHANGE RATE  (cell G1)")
    ws["D15"] = f'="EX CHANGE RATE "&TEXT(G1,"0.00")'
    ws["D15"].alignment = wrap
    row(16, 6, f"INSURANCE  ({v['currency']} — edit G5)", "=G5*G1", None)
    row(17, 7, "SUB TOTAL OF TOTAL PURCHASE AND PRODUCTION COST", "=C11+C12+C13+C14+C15+C16", None)
    ws.cell(17, 3).font = BOLD
    row(18, 8, f'="EXPORT SALE PROFIT MARGIN "&G2&"% ON INR "&TEXT(C17*G2/100,"#,##0.00")', None, "=C17*G2/100")
    row(19, 9, "TOTAL PURCHASE AND EXPORT SELL PRICE IN INR (Rounded)", "=C17", "=C17+D18")
    ws.cell(19, 3).font = BOLD
    ws.cell(19, 4).font = BOLD
    row(20, 10, f"TOTAL C.I.F. {v['pod'] or v['dest']} IN {v['currency']}", "=G6", "=G6")
    ws.cell(20, 3).number_format = '#,##0.00'
    ws.cell(20, 4).number_format = '#,##0.00'
    ws.cell(20, 3).font = BOLD
    ws.cell(20, 4).font = BOLD

    ws.merge_cells("A22:D22")
    ws["A22"] = (
        f"We hereby declare that Export under Invoice # {v['job']} dated {v['date']} "
        f"is {v['cargo']} being purchased from a private vendor, as per the above-given purchase "
        f"and Rig Mounting Bill and the above-declared purchase value and Export sale value are true and correct. "
        f"Further, we confirm that this equipment shall be used for WATER BOREHOLE DRILLING RIG PURPOSE ONLY."
    )
    ws["A22"].alignment = Alignment(wrap_text=True, vertical="top")
    ws.row_dimensions[22].height = 60
    ws.merge_cells("A24:D24")
    ws["A24"] = "WE DO NOT CLAIM ANY BENEFIT OF DUTY DRAWBACK AND RODTEP."
    ws["A24"].font = BOLD
    ws.merge_cells("A26:D26")
    ws["A26"] = f"For {v['exporter']}"
    ws["A26"].font = BOLD
    ws.merge_cells("A28:D28")
    ws["A28"] = v["signatory"]
    ws["A28"].font = BOLD
    ws["A29"] = v["designation"]
    ws["A31"] = f"Date: {v['date']}"
    ws["A32"] = f"Place: {v['place']}"
    ws.merge_cells("A34:D34")
    ws["A34"] = "Working cells G1:G11 are the inputs (FX, margin, FX values, INR purchases). Print area is A1:D32 — A4 portrait."
    ws["A34"].font = SMALL

    ws.column_dimensions["A"].width = 8
    ws.column_dimensions["B"].width = 62
    ws.column_dimensions["C"].width = 22
    ws.column_dimensions["D"].width = 22
    ws.column_dimensions["F"].width = 18
    ws.column_dimensions["G"].width = 16
    ws.print_area = "A1:D32"
    ws.row_dimensions[4].height = 28
    _a4(ws)
    wb.save(out_path)
    return out_path


def fill_valuation_docx(data: Dict[str, Any], out_path: Path) -> Path:
    src = VALUATION_DOCX
    if not src.exists():
        alt = TEMPLATES / "EXPORT_VALUATION_WIP.docx"
        src = alt if alt.exists() else src
    if not src.exists():
        raise FileNotFoundError(
            "Export_Valuation_WIP.docx not found in 00_Masters/Templates/Common/"
        )
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, out_path)
    v = compute_valuation(data)
    doc = Document(str(out_path))

    # Header / footer paragraphs — replace known sample strings when we have live data
    replacements = [
        ("01EXARF/2026-27", v["job"] or "01EXARF/2026-27"),
        ("8-09-2026", v["date"] or "8-09-2026"),
        ("08-09-2026", v["date"] or "08-09-2026"),
    ]
    if v["exporter"] and v["exporter"] != "EXPORTER":
        replacements.append(("GOLDEN GREEN POWER PRIVATE LIMITED", v["exporter"]))
        replacements.append(("GOLDEN GREEN POWER PVT LTD", v["exporter"]))
    if v["signatory"]:
        replacements.append(("SATHIYARAJ MUTHSAMY", v["signatory"]))
        replacements.append(("SATHIYARAJ MUTHUSAMY", v["signatory"]))
    if v["gstin"]:
        replacements.append(("33AAKCG5952G1ZI", v["gstin"]))

    def apply_para(p):
        t = p.text
        nt = t
        for a, b in replacements:
            if a and b and a in nt:
                nt = nt.replace(a, b)
        if nt != t:
            if p.runs:
                p.runs[0].text = nt
                for r in p.runs[1:]:
                    r.text = ""
            else:
                p.add_run(nt)

    for p in doc.paragraphs:
        apply_para(p)
    for tbl in doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    apply_para(p)

    if doc.tables:
        tbl = doc.tables[0]
        # Row 1 particulars + export INR
        if len(tbl.rows) > 1:
            _set_cell(tbl.rows[1].cells[1], v["particulars_1"])
            _set_cell(tbl.rows[1].cells[3], _inr(v["export_inr"]))
        if len(tbl.rows) > 2:
            _set_cell(tbl.rows[2].cells[2], _inr(v["chassis"]) if v["chassis"] else "")
        if len(tbl.rows) > 3:
            _set_cell(tbl.rows[3].cells[2], _inr(v["compressor"]) if v["compressor"] else "")
        if len(tbl.rows) > 4:
            _set_cell(tbl.rows[4].cells[2], _inr(v["fabrication"]) if v["fabrication"] else "")
        if len(tbl.rows) > 5:
            _set_cell(tbl.rows[5].cells[2], _inr(v["spares"]) if v["spares"] else "")
        if len(tbl.rows) > 6:
            _set_cell(tbl.rows[6].cells[1], f"FREIGHT TO {v['pod'] or v['dest']} {v['currency']} {_fxsym(v['freight'], v['currency'])}")
            _set_cell(tbl.rows[6].cells[2], _inr(v["freight_inr"]))
            _set_cell(tbl.rows[6].cells[3], f"EX CHANGE RATE {v['fx']:.2f}")
        if len(tbl.rows) > 7:
            _set_cell(tbl.rows[7].cells[1], f"INSURANCE {v['currency']} {_fxsym(v['insurance'], v['currency'])}")
            _set_cell(tbl.rows[7].cells[2], _inr(v["insurance_inr"]))
        if len(tbl.rows) > 8:
            _set_cell(tbl.rows[8].cells[2], _inr(v["subtotal"]))
        if len(tbl.rows) > 9:
            _set_cell(tbl.rows[9].cells[1], f"EXPORT SALE PROFIT MARGIN {v['margin_pct']:.0f}% ON INR {v['margin']:,.2f}")
            _set_cell(tbl.rows[9].cells[3], _inr(v["margin"]))
        if len(tbl.rows) > 10:
            _set_cell(tbl.rows[10].cells[2], _inr(v["subtotal"]))
            _set_cell(tbl.rows[10].cells[3], _inr(v["export_inr"]))
        if len(tbl.rows) > 11:
            _set_cell(tbl.rows[11].cells[1], f"TOTAL C.I.F. {v['pod'] or v['dest']}\nIN {v['currency']}")
            _set_cell(tbl.rows[11].cells[2], _fxsym(v["cif"], v["currency"]))
            _set_cell(tbl.rows[11].cells[3], f"EXPORT VALUE\n{_fxsym(v['cif'], v['currency'])}")

    doc.save(str(out_path))
    return out_path


def _set_cell(cell, text: str) -> None:
    text = "" if text is None else str(text)
    if cell.paragraphs:
        p = cell.paragraphs[0]
        if p.runs:
            p.runs[0].text = text
            for r in p.runs[1:]:
                r.text = ""
        else:
            p.add_run(text)
        for extra in cell.paragraphs[1:]:
            extra.text = ""
    else:
        cell.text = text


def render_valuation_pdf(data: Dict[str, Any], out_path: Path) -> Path:
    v = compute_valuation(data)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="Co", fontSize=13, fontName="Helvetica-Bold", alignment=TA_CENTER, leading=16, textColor=colors.HexColor("#1F4E79")))
    styles.add(ParagraphStyle(name="Sub", fontSize=8, fontName="Helvetica-Oblique", alignment=TA_CENTER, leading=10))
    styles.add(ParagraphStyle(name="Tiny", fontSize=7.5, fontName="Helvetica", alignment=TA_CENTER, leading=9.5))
    styles.add(ParagraphStyle(name="H", fontSize=11, fontName="Helvetica-Bold", alignment=TA_CENTER, spaceBefore=6, spaceAfter=8))
    styles.add(ParagraphStyle(name="C", fontSize=7.5, fontName="Helvetica", leading=9.5))
    styles.add(ParagraphStyle(name="Cb", fontSize=7.5, fontName="Helvetica-Bold", leading=9.5))
    styles.add(ParagraphStyle(name="Cr", fontSize=7.5, fontName="Helvetica", alignment=TA_RIGHT, leading=9.5))
    styles.add(ParagraphStyle(name="Cc", fontSize=7.5, fontName="Helvetica-Bold", alignment=TA_CENTER, leading=9.5))
    styles.add(ParagraphStyle(name="Decl", fontSize=8, fontName="Helvetica", alignment=TA_JUSTIFY, leading=11))
    styles.add(ParagraphStyle(name="L", fontSize=8, fontName="Helvetica", leading=11))

    story = []
    if v["gstin"]:
        story.append(Paragraph(f"GSTIN: {v['gstin']}", styles["Tiny"]))
    story.append(Paragraph(v["exporter"], styles["Co"]))
    if v["tagline"]:
        story.append(Paragraph(v["tagline"], styles["Sub"]))
    story.append(Paragraph(v["address"].replace("\n", "<br/>"), styles["Tiny"]))
    contact = "  ".join(x for x in [v["phone"] and f"Contact: {v['phone']}", v["email"] and f"e-Mail: {v['email']}"] if x)
    if contact:
        story.append(Paragraph(contact, styles["Tiny"]))
    story.append(Paragraph("DECLARATION OF EXPORT VALUATION", styles["H"]))

    def P(txt, st="C"):
        return Paragraph(str(txt).replace("\n", "<br/>"), styles[st])

    header = [P("SL#", "Cc"), P("PARTICULARS", "Cc"), P("PURCHASE COST", "Cc"), P("EXPORT VALUE IN INR", "Cc")]
    rows = [
        header,
        [P("1", "Cc"), P(v["particulars_1"]), P(""), P(_inr(v["export_inr"]), "Cr")],
        [P("2", "Cc"), P(v["p_chassis"]), P(_inr(v["chassis"]) if v["chassis"] else "", "Cr"), P("")],
        [P("3", "Cc"), P(v["p_compressor"]), P(_inr(v["compressor"]) if v["compressor"] else "", "Cr"), P("")],
        [P("4", "Cc"), P(v["p_fabrication"]), P(_inr(v["fabrication"]) if v["fabrication"] else "", "Cr"), P("")],
        [P("5", "Cc"), P(v["p_spares"]), P(_inr(v["spares"]) if v["spares"] else "", "Cr"), P("")],
        [P("5A", "Cc"), P(f"FREIGHT TO {v['pod'] or v['dest']} {_fxsym(v['freight'], v['currency'])}"), P(_inr(v["freight_inr"]), "Cr"), P(f"EX CHANGE RATE {v['fx']:.2f}")],
        [P("6", "Cc"), P(f"INSURANCE {_fxsym(v['insurance'], v['currency'])}"), P(_inr(v["insurance_inr"]), "Cr"), P("")],
        [P("7", "Cc"), P("SUB TOTAL OF TOTAL PURCHASE AND PRODUCTION COST", "Cb"), P(_inr(v["subtotal"]), "Cr"), P("")],
        [P("8", "Cc"), P(f"EXPORT SALE PROFIT MARGIN {v['margin_pct']:.0f}% ON INR {v['margin']:,.2f}"), P(""), P(_inr(v["margin"]), "Cr")],
        [P("9", "Cc"), P("TOTAL PURCHASE AND EXPORT SELL PRICE IN INR (Rounded off)", "Cb"), P(_inr(v["subtotal"]), "Cr"), P(_inr(v["export_inr"]), "Cr")],
        [P("10", "Cc"), P(f"TOTAL C.I.F. {v['pod'] or v['dest']}<br/>IN {v['currency']}", "Cb"), P(_fxsym(v["cif"], v["currency"]), "Cr"), P(f"EXPORT VALUE<br/>{_fxsym(v['cif'], v['currency'])}", "Cb")],
    ]
    t = Table(rows, colWidths=[14 * mm, 102 * mm, 38 * mm, 36 * mm])
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#333333")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F4E79")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("BACKGROUND", (0, 8), (-1, 8), colors.HexColor("#f3f6f9")),
        ("BACKGROUND", (0, 10), (-1, 11), colors.HexColor("#eef4ea")),
    ]))
    story.append(t)
    story.append(Spacer(1, 8))
    story.append(Paragraph(
        f"We hereby declare that Export under Invoice # <b>{v['job']}</b> dated {v['date']} "
        f"is {v['cargo']} being purchased from a private vendor, as per the above-given purchase "
        f"and Rig Mounting Bill and the above-declared purchase value and Export sale value are true and correct. "
        f"Further, we confirm that this equipment shall be used for WATER BOREHOLE DRILLING RIG PURPOSE ONLY.",
        styles["Decl"],
    ))
    story.append(Spacer(1, 6))
    story.append(Paragraph("WE DO NOT CLAIM ANY BENEFIT OF DUTY DRAWBACK AND RODTEP.", styles["Cb"]))
    story.append(Spacer(1, 14))
    story.append(Paragraph(f"For {v['exporter']}", styles["Cb"]))
    story.append(Spacer(1, 18))
    story.append(Paragraph(v["signatory"], styles["Cb"]))
    story.append(Paragraph(v["designation"], styles["L"]))
    story.append(Spacer(1, 8))
    story.append(Paragraph(f"Date: {v['date']}", styles["L"]))
    story.append(Paragraph(f"Place: {v['place']}", styles["L"]))

    doc = SimpleDocTemplate(
        str(out_path), pagesize=A4,
        leftMargin=12 * mm, rightMargin=12 * mm, topMargin=10 * mm, bottomMargin=12 * mm,
    )
    doc.build(story)
    return out_path


def generate_valuation_pack(data: Dict[str, Any], out_dir: Path, base_filename: str) -> Dict[str, str]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    xlsx = fill_valuation_excel(data, out_dir / f"{base_filename}.xlsx")
    docx = fill_valuation_docx(data, out_dir / f"{base_filename}.docx")
    pdf = render_valuation_pdf(data, out_dir / f"{base_filename}.pdf")
    return {"xlsx": str(xlsx), "docx": str(docx), "pdf": str(pdf)}
