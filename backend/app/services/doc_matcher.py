import os
import re
from typing import Optional

from pypdf import PdfReader
from sqlalchemy.orm import Session

from app.models import Document, Invoice

INVOICE_NUM_PATTERN = re.compile(r"[A-Z0-9]{2,10}[-/]\d{4}[-/]\d{2,8}", re.IGNORECASE)


def _normalize(value: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (value or "").upper())


def extract_text_from_pdf(file_path: str) -> str:
    try:
        reader = PdfReader(file_path)
        chunks = []
        for page in reader.pages[:3]:
            chunks.append(page.extract_text() or "")
        return "\n".join(chunks)
    except Exception:
        return ""


def detect_invoice_number(filename: str, file_path: Optional[str] = None, mime_type: str = "") -> Optional[str]:
    match = INVOICE_NUM_PATTERN.search(filename or "")
    if match:
        return match.group(0).upper()

    if file_path and os.path.isfile(file_path) and (
        "pdf" in (mime_type or "").lower() or file_path.lower().endswith(".pdf")
    ):
        text = extract_text_from_pdf(file_path)
        match = INVOICE_NUM_PATTERN.search(text)
        if match:
            return match.group(0).upper()

    return None


def try_auto_pair_document(db: Session, document: Document, file_path: Optional[str] = None) -> Optional[Invoice]:
    """
    Megpróbálja automatikusan párosítani a feltöltött bizonylatot egy kép nélküli NAV számlához
    a fájlnév vagy a PDF szövege alapján.
    """
    if document.category != "szamla_kep":
        return None

    unpaired_invoices = (
        db.query(Invoice)
        .filter(Invoice.client_id == document.client_id, Invoice.document_id.is_(None))
        .all()
    )
    if not unpaired_invoices:
        return None

    haystack = _normalize(document.original_filename)
    if document.extracted_invoice_number:
        haystack += " " + _normalize(document.extracted_invoice_number)

    if file_path and os.path.isfile(file_path) and (
        "pdf" in (document.mime_type or "").lower() or file_path.lower().endswith(".pdf")
    ):
        haystack += " " + _normalize(extract_text_from_pdf(file_path))

    for inv in unpaired_invoices:
        norm_inv = _normalize(inv.invoice_number)
        if len(norm_inv) >= 5 and norm_inv in haystack:
            inv.document_id = document.id
            if not document.extracted_invoice_number:
                document.extracted_invoice_number = inv.invoice_number
            db.flush()
            return inv

    return None
