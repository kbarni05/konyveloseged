from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import audit
from app.database import get_db
from app.deps import get_current_user
from app.models import Client, Document, Invoice, Message, User
from app.schemas import (
    ClientCreate,
    ClientOut,
    ClientUpdate,
    DashboardStats,
    InvoiceOut,
    MessageCreate,
    MessageOut,
    NavSyncRequest,
    NavSyncResponse,
)
from app.security import decrypt_secret, encrypt_secret
from app.services.doc_matcher import try_auto_pair_document
from app.services.nav_client import NavApiError, NavOnlineSzamlaClient

router = APIRouter(tags=["Ügyfelek és NAV szinkron"])


def _client_to_out(db: Session, client: Client) -> ClientOut:
    inv_count = db.query(func.count(Invoice.id)).filter(Invoice.client_id == client.id).scalar() or 0
    missing_count = (
        db.query(func.count(Invoice.id))
        .filter(Invoice.client_id == client.id, Invoice.document_id.is_(None))
        .scalar()
        or 0
    )
    unexported_count = (
        db.query(func.count(Invoice.id))
        .filter(Invoice.client_id == client.id, Invoice.exported_to_rlb.is_(False))
        .scalar()
        or 0
    )
    has_creds = bool(client.nav_login and client.nav_password_enc and client.nav_signature_key_enc)
    return ClientOut(
        id=client.id,
        name=client.name,
        tax_number=client.tax_number,
        eu_vat_number=client.eu_vat_number,
        address=client.address,
        contact_name=client.contact_name,
        contact_email=client.contact_email,
        contact_phone=client.contact_phone,
        bookkeeping_type=client.bookkeeping_type,
        nav_env=client.nav_env,
        nav_login=client.nav_login,
        portal_token=client.portal_token,
        has_nav_credentials=has_creds,
        last_nav_sync_at=client.last_nav_sync_at,
        created_at=client.created_at,
        invoice_count=inv_count,
        missing_doc_count=missing_count,
        unexported_rlb_count=unexported_count,
    )


def invoice_to_out(inv: Invoice) -> InvoiceOut:
    return InvoiceOut(
        id=inv.id,
        client_id=inv.client_id,
        client_name=inv.client.name if inv.client else None,
        direction=inv.direction,
        invoice_number=inv.invoice_number,
        issue_date=inv.issue_date,
        delivery_date=inv.delivery_date,
        payment_due_date=inv.payment_due_date,
        partner_name=inv.partner_name,
        partner_tax_number=inv.partner_tax_number,
        partner_eu_vat=inv.partner_eu_vat,
        partner_country=inv.partner_country,
        partner_zip=inv.partner_zip,
        partner_city=inv.partner_city,
        partner_address=inv.partner_address,
        net_amount=inv.net_amount,
        vat_amount=inv.vat_amount,
        gross_amount=inv.gross_amount,
        currency=inv.currency,
        exchange_rate=inv.exchange_rate,
        vat_rate=inv.vat_rate,
        payment_method=inv.payment_method,
        nav_transaction_id=inv.nav_transaction_id,
        source=inv.source,
        document_id=inv.document_id,
        document_filename=inv.document.original_filename if inv.document else None,
        exported_to_rlb=inv.exported_to_rlb,
        rlb_exported_at=inv.rlb_exported_at,
        notes=inv.notes,
        created_at=inv.created_at,
    )


@router.get("/api/dashboard", response_model=DashboardStats)
def get_dashboard(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    total_clients = db.query(func.count(Client.id)).scalar() or 0
    total_invoices = db.query(func.count(Invoice.id)).scalar() or 0
    missing_documents = (
        db.query(func.count(Invoice.id)).filter(Invoice.document_id.is_(None)).scalar() or 0
    )
    pending_rlb_export = (
        db.query(func.count(Invoice.id)).filter(Invoice.exported_to_rlb.is_(False)).scalar() or 0
    )
    total_documents = db.query(func.count(Document.id)).scalar() or 0
    recent = db.query(Invoice).order_by(Invoice.issue_date.desc(), Invoice.id.desc()).limit(8).all()
    return DashboardStats(
        total_clients=total_clients,
        total_invoices=total_invoices,
        missing_documents=missing_documents,
        pending_rlb_export=pending_rlb_export,
        total_documents=total_documents,
        recent_invoices=[invoice_to_out(i) for i in recent],
    )


@router.get("/api/clients", response_model=list[ClientOut])
def list_clients(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    clients = db.query(Client).order_by(Client.name.asc()).all()
    return [_client_to_out(db, c) for c in clients]


@router.post("/api/clients", response_model=ClientOut, status_code=status.HTTP_201_CREATED)
def create_client(
    payload: ClientCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    client = Client(
        name=payload.name.strip(),
        tax_number=payload.tax_number.strip(),
        eu_vat_number=payload.eu_vat_number,
        address=payload.address,
        contact_name=payload.contact_name,
        contact_email=payload.contact_email,
        contact_phone=payload.contact_phone,
        bookkeeping_type=payload.bookkeeping_type,
        nav_env=payload.nav_env,
        nav_login=payload.nav_login,
        nav_password_enc=encrypt_secret(payload.nav_password),
        nav_signature_key_enc=encrypt_secret(payload.nav_signature_key),
        nav_exchange_key_enc=encrypt_secret(payload.nav_exchange_key),
    )
    db.add(client)
    db.commit()
    db.refresh(client)
    audit.record(
        db,
        action="client_created",
        actor=current_user.email,
        object_type="client",
        object_id=str(client.id),
        detail={"name": client.name, "tax_number": client.tax_number},
    )
    return _client_to_out(db, client)


@router.put("/api/clients/{client_id}", response_model=ClientOut)
def update_client(
    client_id: int,
    payload: ClientUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Ügyfél nem található.")

    data = payload.model_dump(exclude_unset=True)
    for field in [
        "name",
        "tax_number",
        "eu_vat_number",
        "address",
        "contact_name",
        "contact_email",
        "contact_phone",
        "bookkeeping_type",
        "bank_account",
        "nav_env",
        "nav_login",
    ]:
        if field in data:
            setattr(client, field, data[field])

    if data.get("nav_password"):
        client.nav_password_enc = encrypt_secret(data["nav_password"])
    if data.get("nav_signature_key"):
        client.nav_signature_key_enc = encrypt_secret(data["nav_signature_key"])
    if data.get("nav_exchange_key"):
        client.nav_exchange_key_enc = encrypt_secret(data["nav_exchange_key"])

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Ez a bankszámlaszám már egy másik ügyfélnél szerepel.",
        )
    db.refresh(client)
    audit.record(
        db,
        action="client_updated",
        actor=current_user.email,
        object_type="client",
        object_id=str(client.id),
        detail={"fields": sorted(data.keys())},
    )
    return _client_to_out(db, client)


@router.delete("/api/clients/{client_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_client(
    client_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Ügyfél nem található.")
    name = client.name
    db.delete(client)
    db.commit()
    audit.record(
        db,
        action="client_deleted",
        actor=current_user.email,
        object_type="client",
        object_id=str(client_id),
        detail={"name": name},
    )


@router.post("/api/clients/{client_id}/nav-sync", response_model=NavSyncResponse)
def sync_client_nav(
    client_id: int,
    payload: NavSyncRequest,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Ügyfél nem található.")

    nav_client = NavOnlineSzamlaClient(
        env=client.nav_env,
        tax_number=client.tax_number,
        login=client.nav_login,
        password=decrypt_secret(client.nav_password_enc),
        signature_key=decrypt_secret(client.nav_signature_key_enc),
        exchange_key=decrypt_secret(client.nav_exchange_key_enc),
    )

    try:
        parsed_invoices = nav_client.fetch_invoices(
            date_from=payload.date_from,
            date_to=payload.date_to,
            direction=payload.direction,
        )
    except NavApiError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    created_count = 0
    updated_count = 0

    for item in parsed_invoices:
        existing = (
            db.query(Invoice)
            .filter(
                Invoice.client_id == client.id,
                Invoice.invoice_number == item.invoice_number,
                Invoice.direction == item.direction,
            )
            .first()
        )
        if existing:
            existing.issue_date = item.issue_date
            existing.delivery_date = item.delivery_date
            existing.payment_due_date = item.payment_due_date
            existing.partner_name = item.partner_name
            existing.partner_tax_number = item.partner_tax_number
            existing.partner_eu_vat = item.partner_eu_vat
            existing.partner_country = item.partner_country
            existing.partner_zip = item.partner_zip
            existing.partner_city = item.partner_city
            existing.partner_address = item.partner_address
            existing.net_amount = item.net_amount
            existing.vat_amount = item.vat_amount
            existing.gross_amount = item.gross_amount
            existing.currency = item.currency
            existing.exchange_rate = item.exchange_rate
            existing.vat_rate = item.vat_rate
            existing.payment_method = item.payment_method
            existing.nav_transaction_id = item.nav_transaction_id
            existing.raw_xml = item.raw_xml
            updated_count += 1
        else:
            inv = Invoice(
                client_id=client.id,
                direction=item.direction,
                invoice_number=item.invoice_number,
                issue_date=item.issue_date,
                delivery_date=item.delivery_date,
                payment_due_date=item.payment_due_date,
                partner_name=item.partner_name,
                partner_tax_number=item.partner_tax_number,
                partner_eu_vat=item.partner_eu_vat,
                partner_country=item.partner_country,
                partner_zip=item.partner_zip,
                partner_city=item.partner_city,
                partner_address=item.partner_address,
                net_amount=item.net_amount,
                vat_amount=item.vat_amount,
                gross_amount=item.gross_amount,
                currency=item.currency,
                exchange_rate=item.exchange_rate,
                vat_rate=item.vat_rate,
                payment_method=item.payment_method,
                nav_transaction_id=item.nav_transaction_id,
                source=item.source,
                raw_xml=item.raw_xml,
            )
            db.add(inv)
            created_count += 1

    db.flush()

    # Korábban feltöltött, még nem párosított bizonylatok automatikus párosítása
    auto_paired = 0
    unpaired_docs = (
        db.query(Document)
        .filter(Document.client_id == client.id, Document.category == "szamla_kep")
        .all()
    )
    for doc in unpaired_docs:
        if not doc.invoices:
            matched = try_auto_pair_document(db, doc)
            if matched:
                auto_paired += 1

    client.last_nav_sync_at = datetime.now(timezone.utc)
    db.commit()

    return NavSyncResponse(
        client_id=client.id,
        nav_env=client.nav_env,
        synced_count=len(parsed_invoices),
        created_count=created_count,
        updated_count=updated_count,
        auto_paired_count=auto_paired,
        message=(
            f"Sikeres NAV 3.0 szinkron ({client.nav_env.upper()}): "
            f"{created_count} új, {updated_count} frissített számla, {auto_paired} automatikus párosítás."
        ),
    )


class TaxpayerQueryRequest(BaseModel):
    tax_number: str = Field(..., min_length=8, max_length=32)


def _make_nav_client(client: Client) -> NavOnlineSzamlaClient:
    return NavOnlineSzamlaClient(
        env=client.nav_env,
        tax_number=client.tax_number,
        login=client.nav_login,
        password=decrypt_secret(client.nav_password_enc),
        signature_key=decrypt_secret(client.nav_signature_key_enc),
        exchange_key=decrypt_secret(client.nav_exchange_key_enc),
    )


@router.post("/api/clients/{client_id}/nav-test")
def test_client_nav_connection(
    client_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Ügyfél nem található.")
    try:
        return _make_nav_client(client).token_exchange()
    except NavApiError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/clients/{client_id}/nav-taxpayer")
def query_client_nav_taxpayer(
    client_id: int,
    payload: TaxpayerQueryRequest,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Ügyfél nem található.")
    try:
        return _make_nav_client(client).query_taxpayer(payload.tax_number)
    except NavApiError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/clients/{client_id}/request-missing", response_model=MessageOut)
def request_missing_documents(
    client_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Ügyfél nem található.")

    missing = (
        db.query(Invoice)
        .filter(Invoice.client_id == client.id, Invoice.document_id.is_(None))
        .order_by(Invoice.issue_date.desc())
        .all()
    )
    if not missing:
        body = "Minden NAV-ból letöltött számlához megvan a számlakép! Kérjük, az aktuális havi bankkivonatot töltsd fel, ha még nem történt meg."
    else:
        lines = [
            f"• {inv.invoice_number} ({inv.partner_name}, {inv.gross_amount} {inv.currency}, kelt: {inv.issue_date})"
            for inv in missing[:15]
        ]
        extra = f"\n... és további {len(missing) - 15} db számla." if len(missing) > 15 else ""
        body = (
            f"Kedves {client.contact_name or client.name}!\n"
            f"Az alábbi {len(missing)} db NAV számlához még hiányzik a számlakép (PDF/fotó). "
            f"Kérjük, töltsd fel őket itt a portálon:\n" + "\n".join(lines) + extra
        )

    msg = Message(
        client_id=client.id,
        sender_role="accountant",
        sender_name=current_user.full_name,
        body=body,
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return msg


@router.get("/api/clients/{client_id}/messages", response_model=list[MessageOut])
def get_client_messages(
    client_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return (
        db.query(Message)
        .filter(Message.client_id == client_id)
        .order_by(Message.created_at.asc())
        .all()
    )


@router.post("/api/clients/{client_id}/messages", response_model=MessageOut)
def post_client_message(
    client_id: int,
    payload: MessageCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Ügyfél nem található.")
    msg = Message(
        client_id=client.id,
        sender_role="accountant",
        sender_name=current_user.full_name,
        body=payload.body.strip(),
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return msg
