from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Client, Document, Invoice, Message
from app.routers.clients import invoice_to_out
from app.routers.documents import document_to_out, save_uploaded_document
from app.schemas import DocumentOut, MessageCreate, MessageOut, PortalOverview

router = APIRouter(prefix="/api/portal", tags=["Ügyfél Portál"])


def _get_client_by_token(db: Session, token: str) -> Client:
    client = db.query(Client).filter(Client.portal_token == token).first()
    if not client:
        raise HTTPException(status_code=404, detail="Érvénytelen ügyfél portál hivatkozás.")
    return client


@router.get("/{token}", response_model=PortalOverview)
def get_portal_overview(token: str, db: Session = Depends(get_db)):
    client = _get_client_by_token(db, token)
    missing_invoices = (
        db.query(Invoice)
        .filter(Invoice.client_id == client.id, Invoice.document_id.is_(None))
        .order_by(Invoice.issue_date.desc())
        .all()
    )
    recent_docs = (
        db.query(Document)
        .filter(Document.client_id == client.id)
        .order_by(Document.created_at.desc())
        .limit(20)
        .all()
    )
    messages = (
        db.query(Message)
        .filter(Message.client_id == client.id)
        .order_by(Message.created_at.asc())
        .all()
    )
    return PortalOverview(
        client_name=client.name,
        tax_number=client.tax_number,
        bookkeeping_type=client.bookkeeping_type,
        missing_invoices=[invoice_to_out(i) for i in missing_invoices],
        recent_documents=[document_to_out(d) for d in recent_docs],
        messages=messages,
    )


@router.post("/{token}/upload", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
def portal_upload_document(
    token: str,
    category: str = Form("szamla_kep"),
    bank_source: Optional[str] = Form(None),
    notes: Optional[str] = Form(None),
    invoice_id: Optional[int] = Form(None),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    client = _get_client_by_token(db, token)
    doc = save_uploaded_document(
        db=db,
        client_id=client.id,
        file=file,
        category=category,
        uploaded_by="client",
        bank_source=bank_source,
        notes=notes,
        invoice_id=invoice_id,
    )
    return document_to_out(doc)


@router.post("/{token}/messages", response_model=MessageOut, status_code=status.HTTP_201_CREATED)
def portal_send_message(
    token: str,
    payload: MessageCreate,
    db: Session = Depends(get_db),
):
    client = _get_client_by_token(db, token)
    msg = Message(
        client_id=client.id,
        sender_role="client",
        sender_name=payload.sender_name or client.contact_name or client.name,
        body=payload.body.strip(),
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return msg
