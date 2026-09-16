"""
High-quality PDF generation for Commercial Invoice and Packing List using ReportLab.
"""
from pathlib import Path
from typing import Dict, Any
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.enums import TA_RIGHT, TA_CENTER

def _get(data: Dict, *keys, default=""):
    for k in keys:
        if k in data and data[k] is not None:
            return str(data[k])
        if k.startswith("company.") and "company" in data:
            parts = k.split(".")
            cur = data["company"]
            for p in parts[1:]:
                if isinstance(cur, dict) and p in cur:
                    cur = cur[p]
                else:
                    cur = None
                    break
            if cur is not None:
                return str(cur)
    return default

def render_invoice_pdf(data: Dict[str, Any], pdf_path: Path) -> Path:
    pdf_path = Path(pdf_path)
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(pdf_path), pagesize=A4,
        leftMargin=15*mm, rightMargin=15*mm, topMargin=12*mm, bottomMargin=12*mm)
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="Company", fontSize=14, textColor=colors.HexColor("#0f4c81"), fontName="Helvetica-Bold", spaceAfter=2))
    styles.add(ParagraphStyle(name="Small", fontSize=8, textColor=colors.HexColor("#444444"), leading=10))
    styles.add(ParagraphStyle(name="DocTitle", fontSize=11, textColor=colors.HexColor("#0f4c81"), fontName="Helvetica-Bold", alignment=TA_RIGHT))
    styles.add(ParagraphStyle(name="Normal9", fontSize=9, leading=12))
    styles.add(ParagraphStyle(name="Right", fontSize=9, alignment=TA_RIGHT))

    brand = _get(data, "company.brand", default="BREEZYPRO LOGISTICS LLP / ARKEX")
    address = _get(data, "company.address", default="")
    email = _get(data, "company.email", default="")
    iec = _get(data, "company.iec", default="")
    legal = _get(data, "company.legal_name", default="")
    signatory = _get(data, "company.signatory_default", default="Authorized Signatory")
    bank_name = _get(data, "company.bank.name", default="")
    bank_ac = _get(data, "company.bank.account_no", default="")
    bank_ifsc = _get(data, "company.bank.ifsc", default="")
    bank_swift = _get(data, "company.bank.swift", default="")
    job_number = _get(data, "job_number")
    job_date = _get(data, "job_date")
    consignee = _get(data, "consignee_name", default="Consignee")
    cons_addr = _get(data, "consignee_address")
    tax_id = _get(data, "consignee_tax_id")
    pol = _get(data, "pol", default="Kamarajar / Ennore")
    pod = _get(data, "pod")
    dest = _get(data, "dest_country")
    incoterms = _get(data, "incoterms", default="CIF")
    mode = _get(data, "transport_mode", default="Sea RO-RO")
    cargo = _get(data, "cargo_description", default="Borehole drilling equipment")
    hs = _get(data, "hs_code", default="")
    pkg = _get(data, "package_type", default="Units")
    gross = _get(data, "gross_weight", default="")
    net = _get(data, "net_weight", default="")
    cbm = _get(data, "cbm", default="")
    fob = _get(data, "fob_value", default="0.00")
    freight = _get(data, "freight_cost", default="0.00")
    total = _get(data, "invoice_total", default="0.00")

    story = []
    header_data = [
        [Paragraph(brand, styles["Company"]), Paragraph("COMMERCIAL INVOICE", styles["DocTitle"])],
        [Paragraph(f"{address}<br/>Email: {email} | IEC: {iec}", styles["Small"]),
         Paragraph(f"<b>{job_number}</b><br/><font size=\'8\'>Date: {job_date}</font>", styles["Right"])],
    ]
    t = Table(header_data, colWidths=[110*mm, 70*mm])
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOX", (1, 0), (1, -1), 0.5, colors.black),
        ("LEFTPADDING", (1, 0), (1, -1), 6), ("RIGHTPADDING", (1, 0), (1, -1), 6),
        ("TOPPADDING", (1, 0), (1, -1), 4), ("BOTTOMPADDING", (1, 0), (1, -1), 4),
    ]))
    story.append(t)
    story.append(Spacer(1, 6*mm))

    left = Paragraph(f"<b>CONSIGNEE / BUYER:</b><br/>{consignee}<br/>{cons_addr}<br/>{pod} / {dest}<br/><font size=\'8\'>Tax ID: {tax_id}</font>", styles["Normal9"])
    right = Paragraph(f"<b>SHIPMENT DETAILS:</b><br/><b>Port of Loading:</b> {pol}<br/><b>Port of Discharge:</b> {pod}<br/><b>Country of Origin:</b> India<br/><b>Incoterms:</b> {incoterms} | <b>Mode:</b> {mode}", styles["Normal9"])
    t2 = Table([[left, right]], colWidths=[90*mm, 90*mm])
    t2.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.5, colors.black), ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.black),
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(t2)
    story.append(Spacer(1, 5*mm))

    header_style = ParagraphStyle("TH", fontSize=8, textColor=colors.white, fontName="Helvetica-Bold")
    cell_style = ParagraphStyle("TD", fontSize=8.5, leading=11)
    items_header = [Paragraph("S/N", header_style), Paragraph("Description of Goods & HS Code", header_style),
                    Paragraph("Gross / Net Wt", header_style), Paragraph("Volume (CBM)", header_style),
                    Paragraph("Total Amount (USD)", header_style)]
    desc = Paragraph(f"<b>{cargo}</b><br/><font size=\'7.5\'>HS Code: {hs}<br/>Package Type: {pkg}</font>", cell_style)
    wt = Paragraph(f"{gross} KGs<br/><font size=\'7.5\'>Net: {net} KGs</font>", ParagraphStyle("C", fontSize=8.5, alignment=TA_CENTER))
    items_row = [Paragraph("1", ParagraphStyle("C", fontSize=8.5, alignment=TA_CENTER)), desc, wt,
                 Paragraph(f"{cbm} CBM", ParagraphStyle("C", fontSize=8.5, alignment=TA_CENTER)),
                 Paragraph(f"${fob}", ParagraphStyle("R", fontSize=8.5, alignment=TA_RIGHT))]
    t3 = Table([items_header, items_row], colWidths=[12*mm, 80*mm, 30*mm, 28*mm, 30*mm])
    t3.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f4c81")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.black), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(t3)
    story.append(Spacer(1, 5*mm))

    decl = Paragraph(f"<b>DECLARATION:</b><br/>We declare that this invoice shows the actual price of the goods described and that all particulars are true and correct. Goods originating from India.<br/><br/><b>BANK DETAILS FOR REMITTANCE:</b><br/>{bank_name}<br/>A/C No: {bank_ac} | IFSC: {bank_ifsc} | SWIFT: {bank_swift}", styles["Small"])
    totals = Paragraph(f"FOB Value: ${fob}<br/>Estimated Freight: ${freight}<br/><b>Invoice Total: ${total}</b>", styles["Right"])
    t4 = Table([[decl, totals]], colWidths=[110*mm, 70*mm])
    t4.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.5, colors.black), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(t4)
    story.append(Spacer(1, 12*mm))

    sig = Paragraph("<font size=\'7.5\'>This is a computer-generated export document via BreezyPro ERP.</font>", styles["Small"])
    sign = Paragraph(f"<b>For {legal}</b><br/><br/><br/>____________________________<br/>{signatory}", styles["Right"])
    t5 = Table([[sig, sign]], colWidths=[90*mm, 90*mm])
    t5.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(t5)
    doc.build(story)
    return pdf_path

def render_packing_pdf(data: Dict[str, Any], pdf_path: Path) -> Path:
    pdf_path = Path(pdf_path)
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(pdf_path), pagesize=A4,
        leftMargin=15*mm, rightMargin=15*mm, topMargin=12*mm, bottomMargin=12*mm)
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="Company", fontSize=14, textColor=colors.HexColor("#2b7a78"), fontName="Helvetica-Bold", spaceAfter=2))
    styles.add(ParagraphStyle(name="Small", fontSize=8, textColor=colors.HexColor("#444444"), leading=10))
    styles.add(ParagraphStyle(name="DocTitle", fontSize=11, textColor=colors.HexColor("#2b7a78"), fontName="Helvetica-Bold", alignment=TA_RIGHT))
    styles.add(ParagraphStyle(name="Normal9", fontSize=9, leading=12))
    styles.add(ParagraphStyle(name="Right", fontSize=9, alignment=TA_RIGHT))

    brand = _get(data, "company.brand", default="BREEZYPRO LOGISTICS LLP / ARKEX")
    address = _get(data, "company.address", default="")
    legal = _get(data, "company.legal_name", default="")
    signatory = _get(data, "company.signatory_default", default="Authorized Signatory")
    job_number = _get(data, "job_number")
    job_date = _get(data, "job_date")
    pol = _get(data, "pol", default="Kamarajar / Ennore")
    pod = _get(data, "pod")
    mode = _get(data, "transport_mode", default="Sea RO-RO")
    incoterms = _get(data, "incoterms", default="CIF")
    cargo = _get(data, "cargo_description", default="")
    hs = _get(data, "hs_code", default="")
    pkg = _get(data, "package_type", default="Units")
    gross = _get(data, "gross_weight", default="")
    net = _get(data, "net_weight", default="")
    cbm = _get(data, "cbm", default="")

    story = []
    header_data = [
        [Paragraph(brand, styles["Company"]), Paragraph("PACKING & WEIGHT LIST", styles["DocTitle"])],
        [Paragraph(f"Export Logistics & Documentation Division<br/>{address}", styles["Small"]),
         Paragraph(f"<b>{job_number}</b><br/><font size=\'8\'>Date: {job_date}</font>", styles["Right"])],
    ]
    t = Table(header_data, colWidths=[110*mm, 70*mm])
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOX", (1, 0), (1, -1), 0.5, colors.black),
        ("LEFTPADDING", (1, 0), (1, -1), 6), ("TOPPADDING", (1, 0), (1, -1), 4), ("BOTTOMPADDING", (1, 0), (1, -1), 4),
    ]))
    story.append(t)
    story.append(Spacer(1, 6*mm))

    left = Paragraph(f"<b>SHIPPER / EXPORTER:</b><br/>{legal}<br/>Origin: Thiruchengode, India<br/>Port of Loading: {pol}", styles["Normal9"])
    right = Paragraph(f"<b>CONSIGNEE / DESTINATION:</b><br/>Port of Discharge: {pod}<br/>Transport Mode: {mode}<br/>Incoterms: {incoterms}", styles["Normal9"])
    t2 = Table([[left, right]], colWidths=[90*mm, 90*mm])
    t2.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.5, colors.black), ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.black),
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(t2)
    story.append(Spacer(1, 5*mm))

    header_style = ParagraphStyle("TH", fontSize=8, textColor=colors.white, fontName="Helvetica-Bold")
    cell_style = ParagraphStyle("TD", fontSize=8.5, leading=11)
    items_header = [Paragraph("Marks & Nos", header_style), Paragraph("Description of Packages & Cargo", header_style),
                    Paragraph("Gross Wt", header_style), Paragraph("Net Wt", header_style), Paragraph("Meas. (CBM)", header_style)]
    desc = Paragraph(f"<b>{cargo}</b><br/><font size=\'7.5\'>HS Code: {hs}<br/>Container / Unit Type: {pkg}</font>", cell_style)
    items_row = [
        Paragraph("<b>BP/EXP/2026</b><br/><font size=\'7.5\'>1 to 01</font>", ParagraphStyle("C", fontSize=8, alignment=TA_CENTER)),
        desc,
        Paragraph(f"{gross} KGs", ParagraphStyle("C", fontSize=8.5, alignment=TA_CENTER)),
        Paragraph(f"{net} KGs", ParagraphStyle("C", fontSize=8.5, alignment=TA_CENTER)),
        Paragraph(f"{cbm} CBM", ParagraphStyle("C", fontSize=8.5, alignment=TA_CENTER)),
    ]
    t3 = Table([items_header, items_row], colWidths=[28*mm, 75*mm, 25*mm, 25*mm, 27*mm])
    t3.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2b7a78")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.black), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(t3)
    story.append(Spacer(1, 5*mm))

    left = Paragraph(f"<b>Total Number of Packages:</b> 1 Unit / Assembly<br/><b>Handling Instructions:</b> Handle with Care. Top Heavy Equipment.", styles["Normal9"])
    right = Paragraph(f"<b>Total Gross Weight:</b> {gross} KGs<br/><b>Total Net Weight:</b> {net} KGs<br/><b>Total Volume:</b> {cbm} CBM", styles["Right"])
    t4 = Table([[left, right]], colWidths=[100*mm, 80*mm])
    t4.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.5, colors.black), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(t4)
    story.append(Spacer(1, 15*mm))

    sig = Paragraph("<font size=\'7.5\'>Certified true and correct weight and measurements.</font>", styles["Small"])
    sign = Paragraph(f"<b>For {legal}</b><br/><br/><br/>____________________________<br/>{signatory}", styles["Right"])
    t5 = Table([[sig, sign]], colWidths=[90*mm, 90*mm])
    story.append(t5)
    doc.build(story)
    return pdf_path
