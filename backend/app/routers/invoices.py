from datetime import date, datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.deps import get_current_user
from app.models import Client, Document, Invoice, User
from app.routers.clients import invoice_to_out
from app.schemas import InvoiceOut, InvoicePairRequest, RlbExportRequest
from app.services.rlb_exporter import (
    export_rlb_csv,
    export_rlb_dbf_egyszeres,
    export_rlb_dbf_kettos,
    export_rlb_zip_bundle,
)
from app.services.rlb_importer import (
    import_rlb_dbf_invoices,
    inspect_dbf_schema,
    list_nas_dbf_files,
    resolve_nas_file,
)

router = APIRouter(tags=["Számlák és RLB export"])


@router.get("/api/invoices", response_model=list[InvoiceOut])
def list_invoices(
    client_id: Optional[int] = Query(default=None),
    direction: Optional[str] = Query(default=None),
    missing_doc: Optional[bool] = Query(default=None),
    exported_to_rlb: Optional[bool] = Query(default=None),
    date_from: Optional[date] = Query(default=None),
    date_to: Optional[date] = Query(default=None),
    search: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    q = db.query(Invoice)
    if client_id is not None:
        q = q.filter(Invoice.client_id == client_id)
    if direction in ("INBOUND", "OUTBOUND"):
        q = q.filter(Invoice.direction == direction)
    if missing_doc is True:
        q = q.filter(Invoice.document_id.is_(None))
    elif missing_doc is False:
        q = q.filter(Invoice.document_id.is_not(None))
    if exported_to_rlb is not None:
        q = q.filter(Invoice.exported_to_rlb.is_(exported_to_rlb))
    if date_from:
        q = q.filter(Invoice.issue_date >= date_from)
    if date_to:
        q = q.filter(Invoice.issue_date <= date_to)
    if search:
        term = f"%{search.strip()}%"
        q = q.filter(
            (Invoice.invoice_number.ilike(term))
            | (Invoice.partner_name.ilike(term))
            | (Invoice.partner_tax_number.ilike(term))
        )

    invoices = q.order_by(Invoice.issue_date.desc(), Invoice.id.desc()).all()
    return [invoice_to_out(i) for i in invoices]


@router.get("/api/invoices/{invoice_id}/xml")
def get_invoice_xml(
    invoice_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Számla nem található.")
    if not inv.raw_xml:
        raise HTTPException(status_code=404, detail="Ehhez a számlához nem tartozik NAV XML.")
    return Response(
        content=inv.raw_xml.encode("utf-8"),
        media_type="application/xml",
        headers={"Content-Disposition": f'inline; filename="{inv.invoice_number}.xml"'},
    )


@router.post("/api/invoices/{invoice_id}/pair", response_model=InvoiceOut)
def pair_invoice_document(
    invoice_id: int,
    payload: InvoicePairRequest,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Számla nem található.")

    if payload.document_id is None:
        inv.document_id = None
    else:
        doc = (
            db.query(Document)
            .filter(Document.id == payload.document_id, Document.client_id == inv.client_id)
            .first()
        )
        if not doc:
            raise HTTPException(status_code=404, detail="Bizonylat nem található ennél az ügyfélnél.")
        inv.document_id = doc.id

    db.commit()
    db.refresh(inv)
    return invoice_to_out(inv)


def _query_for_rlb(db: Session, payload: RlbExportRequest) -> list[Invoice]:
    q = db.query(Invoice).filter(Invoice.client_id == payload.client_id)
    if payload.date_from:
        q = q.filter(Invoice.issue_date >= payload.date_from)
    if payload.date_to:
        q = q.filter(Invoice.issue_date <= payload.date_to)
    if payload.direction in ("OUTBOUND", "INBOUND"):
        q = q.filter(Invoice.direction == payload.direction)
    if payload.only_unexported:
        q = q.filter(Invoice.exported_to_rlb.is_(False))
    return q.order_by(Invoice.issue_date.asc(), Invoice.id.asc()).all()


@router.post("/api/rlb/preview", response_model=list[InvoiceOut])
def preview_rlb_export(
    payload: RlbExportRequest,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    invoices = _query_for_rlb(db, payload)
    return [invoice_to_out(i) for i in invoices]


@router.post("/api/rlb/export")
def run_rlb_export(
    payload: RlbExportRequest,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    client = db.query(Client).filter(Client.id == payload.client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Ügyfél nem található.")

    invoices = _query_for_rlb(db, payload)
    if not invoices:
        raise HTTPException(status_code=400, detail="Nincs a szűrésnek megfelelő exportálható számla.")

    if payload.format == "dbf_kettos":
        content = export_rlb_dbf_kettos(invoices)
        filename = "KSZLAKET.DBF"
        media_type = "application/octet-stream"
    elif payload.format == "dbf_egyszeres":
        content = export_rlb_dbf_egyszeres(invoices)
        filename = "KSZAMLAK.DBF"
        media_type = "application/octet-stream"
    elif payload.format == "csv":
        content = export_rlb_csv(invoices, encoding=payload.csv_encoding)
        filename = f"rlb_import_{client.tax_number[:8]}_{date.today().strftime('%Y%m%d')}.csv"
        media_type = "text/csv"
    else:
        content = export_rlb_zip_bundle(
            invoices=invoices,
            bookkeeping_type=client.bookkeeping_type,
            upload_dir=settings.upload_dir,
            csv_encoding=payload.csv_encoding,
        )
        filename = f"rlb_csomag_{client.tax_number[:8]}_{date.today().strftime('%Y%m%d')}.zip"
        media_type = "application/zip"

    if payload.mark_as_exported:
        now = datetime.now(timezone.utc)
        for inv in invoices:
            inv.exported_to_rlb = True
            inv.rlb_exported_at = now
        db.commit()

    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


class RlbNasInspectRequest(BaseModel):
    relative_path: str


class RlbNasImportRequest(BaseModel):
    client_id: int
    relative_path: str
    default_direction: Literal["OUTBOUND", "INBOUND"] = "OUTBOUND"
    mark_as_booked: bool = True


@router.get("/api/rlb/nas/files")
def get_rlb_nas_files(_: User = Depends(get_current_user)):
    files = list_nas_dbf_files(settings.rlb_nas_dir)
    return {
        "nas_dir": settings.rlb_nas_dir,
        "available": len(files) > 0,
        "files": files,
    }


@router.post("/api/rlb/inspect/upload")
def inspect_uploaded_rlb_dbf(
    file: UploadFile = File(...),
    _: User = Depends(get_current_user),
):
    data = file.file.read()
    try:
        return inspect_dbf_schema(data, filename=file.filename or "feltoltott.dbf")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/rlb/inspect/nas")
def inspect_nas_rlb_dbf(
    payload: RlbNasInspectRequest,
    _: User = Depends(get_current_user),
):
    try:
        path = resolve_nas_file(settings.rlb_nas_dir, payload.relative_path)
        with open(path, "rb") as f:
            data = f.read()
        return inspect_dbf_schema(data, filename=payload.relative_path)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/rlb/import/upload")
def import_uploaded_rlb_dbf(
    client_id: int = Form(...),
    default_direction: Literal["OUTBOUND", "INBOUND"] = Form("OUTBOUND"),
    mark_as_booked: bool = Form(True),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Ügyfél nem található.")
    data = file.file.read()
    try:
        return import_rlb_dbf_invoices(
            db=db,
            client=client,
            data=data,
            filename=file.filename or "import.dbf",
            default_direction=default_direction,
            mark_as_booked=mark_as_booked,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/rlb/import/nas")
def import_nas_rlb_dbf(
    payload: RlbNasImportRequest,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    client = db.query(Client).filter(Client.id == payload.client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Ügyfél nem található.")
    try:
        path = resolve_nas_file(settings.rlb_nas_dir, payload.relative_path)
        with open(path, "rb") as f:
            data = f.read()
        return import_rlb_dbf_invoices(
            db=db,
            client=client,
            data=data,
            filename=payload.relative_path,
            default_direction=payload.default_direction,
            mark_as_booked=payload.mark_as_booked,
        )
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
