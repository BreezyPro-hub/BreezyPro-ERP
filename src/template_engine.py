"""
Template Engine - fills .docx / .xlsx templates and converts to PDF.
Placeholders in Word: {{key}} or {{data.job_number}}
Excel: named cells or simple {{key}} in cells.
"""
from pathlib import Path
from typing import Dict, Any, Optional, Tuple
import shutil
import re
from datetime import datetime
from copy import deepcopy

from docx import Document
from docx.shared import Pt, Inches, RGBColor
from openpyxl import load_workbook
from openpyxl.styles import Font, Alignment, Border, Side, PatternFill

# PDF conversion
try:
    from xhtml2pdf import pisa
    HAS_XHTML2PDF = True
except ImportError:
    HAS_XHTML2PDF = False

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "00_Masters" / "Templates"

def _replace_in_paragraph(paragraph, mapping: Dict[str, str]):
    """Replace {{placeholders}} inside a paragraph while preserving runs as much as possible."""
    full = paragraph.text
    if "{{" not in full:
        return
    new_text = full
    for key, val in mapping.items():
        new_text = new_text.replace(f"{{{{{key}}}}}", str(val if val is not None else ""))
    if new_text != full:
        # Clear runs and write new text
        for run in paragraph.runs:
            run.text = ""
        if paragraph.runs:
            paragraph.runs[0].text = new_text
        else:
            paragraph.add_run(new_text)

def fill_docx(template_path: Path, output_path: Path, data: Dict[str, Any]) -> Path:
    """
    Fill a .docx template. Supports {{key}} placeholders anywhere in the document.
    Flat dict is expected (or nested with dot notation prepared upstream).
    """
    doc = Document(str(template_path))
    # Flatten nested dicts for simple replacement
    flat = _flatten(data)

    for para in doc.paragraphs:
        _replace_in_paragraph(para, flat)

    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for para in cell.paragraphs:
                    _replace_in_paragraph(para, flat)

    # Headers / footers
    for section in doc.sections:
        for header in [section.header, section.footer]:
            for para in header.paragraphs:
                _replace_in_paragraph(para, flat)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    return output_path

def fill_xlsx(template_path: Path, output_path: Path, data: Dict[str, Any]) -> Path:
    """
    Fill an .xlsx template. Looks for {{key}} in any cell and replaces it.
    Also supports simple named ranges if present.
    """
    wb = load_workbook(str(template_path))
    flat = _flatten(data)

    for sheet in wb.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                if cell.value and isinstance(cell.value, str) and "{{" in cell.value:
                    new_val = cell.value
                    for key, val in flat.items():
                        new_val = new_val.replace(f"{{{{{key}}}}}", str(val if val is not None else ""))
                    cell.value = new_val

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(output_path))
    return output_path

def _flatten(d: Dict, parent_key: str = "", sep: str = ".") -> Dict[str, str]:
    items = []
    for k, v in d.items():
        new_key = f"{parent_key}{sep}{k}" if parent_key else k
        if isinstance(v, dict):
            items.extend(_flatten(v, new_key, sep).items())
        else:
            items.append((new_key, v))
            # also keep short key
            if parent_key:
                items.append((k, v))
    return dict(items)

def docx_to_pdf_simple(docx_path: Path, pdf_path: Path) -> Optional[Path]:
    """
    Lightweight conversion: render a clean HTML representation then use xhtml2pdf.
    Good enough for commercial invoices / packing lists / covering letters.
    For perfect fidelity later we can switch to LibreOffice headless.
    """
    if not HAS_XHTML2PDF:
        return None

    doc = Document(str(docx_path))
    html_parts = [
        "<!DOCTYPE html><html><head><meta charset='utf-8'>",
        "<style>",
        "body{font-family:Helvetica,Arial,sans-serif;font-size:10pt;color:#111;margin:20px;}",
        "h1{font-size:16pt;color:#0f4c81;} h2{font-size:13pt;}",
        "table{border-collapse:collapse;width:100%;margin:10px 0;}",
        "td,th{border:1px solid #333;padding:6px;vertical-align:top;}",
        ".bold{font-weight:bold;}",
        "</style></head><body>"
    ]

    for para in doc.paragraphs:
        style = para.style.name if para.style else ""
        text = para.text.strip()
        if not text:
            html_parts.append("<br/>")
            continue
        if "Heading" in style or text.isupper() and len(text) < 60:
            html_parts.append(f"<h2>{text}</h2>")
        else:
            html_parts.append(f"<p>{text}</p>")

    for table in doc.tables:
        html_parts.append("<table>")
        for i, row in enumerate(table.rows):
            html_parts.append("<tr>")
            tag = "th" if i == 0 else "td"
            for cell in row.cells:
                html_parts.append(f"<{tag}>{cell.text}</{tag}>")
            html_parts.append("</tr>")
        html_parts.append("</table>")

    html_parts.append("</body></html>")
    html = "\n".join(html_parts)

    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    with open(pdf_path, "w+b") as f:
        pisa.CreatePDF(html, dest=f)
    return pdf_path if pdf_path.exists() else None

def generate_document(
    template_name: str,
    data: Dict[str, Any],
    output_dir: Path,
    base_filename: str,
    also_pdf: bool = True
) -> Tuple[Optional[Path], Optional[Path]]:
    """
    High-level: find template, fill it, optionally convert to PDF.
    Returns (docx_or_xlsx_path, pdf_path)
    """
    # Search order
    candidates = [
        TEMPLATES_DIR / "Common" / template_name,
        TEMPLATES_DIR / "Remittance" / template_name,
        TEMPLATES_DIR / "Country_Specific" / template_name,
        TEMPLATES_DIR / template_name,
    ]
    template_path = None
    for c in candidates:
        if c.exists():
            template_path = c
            break
    if not template_path:
        raise FileNotFoundError(f"Template not found: {template_name}")

    suffix = template_path.suffix.lower()
    out_file = output_dir / f"{base_filename}{suffix}"

    if suffix == ".docx":
        filled = fill_docx(template_path, out_file, data)
        pdf = None
        if also_pdf:
            pdf_path = output_dir / f"{base_filename}.pdf"
            pdf = docx_to_pdf_simple(filled, pdf_path)
        return filled, pdf
    elif suffix in (".xlsx", ".xlsm"):
        filled = fill_xlsx(template_path, out_file, data)
        # Excel → PDF is harder; we leave PDF for later or use LibreOffice
        return filled, None
    else:
        raise ValueError(f"Unsupported template type: {suffix}")
