import os
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.deps import get_current_user
from app.models import Client, Document, Invoice, User
from app.schemas import DocumentOut
from app.services.bank_parser import parse_bank_statement, transactions_to_rlb_bank_csv
from app.services.doc_matcher import detect_invoice_number, try_auto_pair_document

router = APIRouter(prefix="/api/documents", tags=["Bizonylatok"])


def document_to_out(doc: Document) -> DocumentOut:
    paired_inv = doc.invoices[0] if doc.invoices else None
    return DocumentOut(
        id=doc.id,
        client_id=doc.client_id,
        category=doc.category,
        bank_source=doc.bank_source,
        original_filename=doc.original_filename,
        mime_type=doc.mime_type,
        file_size=doc.file_size,
        uploaded_by=doc.uploaded_by,
        extracted_invoice_number=doc.extracted_invoice_number,
        notes=doc.notes,
        created_at=doc.created_at,
        paired_invoice_id=paired_inv.id if paired_inv else None,
        paired_invoice_number=paired_inv.invoice_number if paired_inv else None,
    )


def save_uploaded_document(
    db: Session,
    client_id: int,
    file: UploadFile,
    category: str,
    uploaded_by: str,
    bank_source: Optional[str] = None,
    notes: Optional[str] = None,
    invoice_id: Optional[int] = None,
) -> Document:
    os.makedirs(settings.upload_dir, exist_ok=True)
    orig_name = os.path.basename(file.filename or "bizonylat.bin")
    _, ext = os.path.splitext(orig_name)
    stored_name = f"{client_id}_{uuid.uuid4().hex}{ext.lower()}"
    full_path = os.path.join(settings.upload_dir, stored_name)

    content = file.file.read()
    with open(full_path, "wb") as f:
        f.write(content)

    mime_type = file.content_type or "application/octet-stream"
    detected_num = detect_invoice_number(orig_name, full_path, mime_type)

    doc = Document(
        client_id=client_id,
        category=category,
        bank_source=bank_source,
        original_filename=orig_name,
        stored_filename=stored_name,
        mime_type=mime_type,
        file_size=len(content),
        uploaded_by=uploaded_by,
        extracted_invoice_number=detected_num,
        notes=notes,
    )
    db.add(doc)
    db.flush()

    if invoice_id is not None:
        inv = (
            db.query(Invoice)
            .filter(Invoice.id == invoice_id, Invoice.client_id == client_id)
            .first()
        )
        if inv:
            inv.document_id = doc.id
            if not doc.extracted_invoice_number:
                doc.extracted_invoice_number = inv.invoice_number
    else:
        try_auto_pair_document(db, doc, full_path)

    db.commit()
    db.refresh(doc)
    return doc


@router.get("", response_model=list[DocumentOut])
def list_documents(
    client_id: Optional[int] = Query(default=None),
    category: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    q = db.query(Document)
    if client_id is not None:
        q = q.filter(Document.client_id == client_id)
    if category:
        q = q.filter(Document.category == category)
    docs = q.order_by(Document.created_at.desc()).all()
    return [document_to_out(d) for d in docs]


@router.post("/upload", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
def upload_document(
    client_id: int = Form(...),
    category: str = Form("szamla_kep"),
    bank_source: Optional[str] = Form(None),
    notes: Optional[str] = Form(None),
    invoice_id: Optional[int] = Form(None),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Ügyfél nem található.")
    doc = save_uploaded_document(
        db=db,
        client_id=client_id,
        file=file,
        category=category,
        uploaded_by="accountant",
        bank_source=bank_source,
        notes=notes,
        invoice_id=invoice_id,
    )
    return document_to_out(doc)


@router.get("/{document_id}/download")
def download_document(
    document_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Bizonylat nem található.")
    full_path = os.path.join(settings.upload_dir, doc.stored_filename)
    if not os.path.isfile(full_path):
        raise HTTPException(status_code=404, detail="A feltöltött fájl nem található a lemezen.")
    return FileResponse(
        path=full_path,
        filename=doc.original_filename,
        media_type=doc.mime_type,
    )


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Bizonylat nem található.")
    full_path = os.path.join(settings.upload_dir, doc.stored_filename)
    if os.path.isfile(full_path):
        try:
            os.remove(full_path)
        except OSError:
            pass
    db.delete(doc)
    db.commit()


@router.post("/{document_id}/parse-bank")
def parse_uploaded_bank_document(
    document_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Bizonylat nem található.")
    full_path = os.path.join(settings.upload_dir, doc.stored_filename)
    if not os.path.isfile(full_path):
        raise HTTPException(status_code=404, detail="A fájl nem található a lemezen.")
    with open(full_path, "rb") as f:
        data = f.read()
    return parse_bank_statement(data, doc.original_filename, bank_hint=doc.bank_source or "")


@router.post("/{document_id}/export-rlb-bank")
def export_bank_document_rlb_csv(
    document_id: int,
    encoding: str = Query(default="cp1250"),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Bizonylat nem található.")
    full_path = os.path.join(settings.upload_dir, doc.stored_filename)
    if not os.path.isfile(full_path):
        raise HTTPException(status_code=404, detail="A fájl nem található a lemezen.")
    with open(full_path, "rb") as f:
        data = f.read()
    parsed = parse_bank_statement(data, doc.original_filename, bank_hint=doc.bank_source or "")
    csv_bytes = transactions_to_rlb_bank_csv(parsed["transactions"], encoding=encoding)
    base, _ = os.path.splitext(doc.original_filename)
    return Response(
        content=csv_bytes,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="rlb_bank_{base}.csv"'},
    )
