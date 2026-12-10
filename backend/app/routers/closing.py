from calendar import monthrange
from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models import Client, Document, Invoice, Message, MonthlyClosing, User

router = APIRouter(prefix="/api/closing", tags=["Havi zárás"])


class ClosingUpdateRequest(BaseModel):
    status: Literal["hianyos", "feltoltve", "lezarva"]
    bank_statement_ok: Optional[bool] = None
    notes: Optional[str] = None


@router.get("")
def get_monthly_closing_matrix(
    year: int = Query(default=date.today().year, ge=2020, le=2035),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    clients = db.query(Client).order_by(Client.name.asc()).all()
    closings = db.query(MonthlyClosing).filter(MonthlyClosing.year == year).all()
    closing_map = {(c.client_id, c.month): c for c in closings}

    year_start = date(year, 1, 1)
    year_end = date(year, 12, 31)
    invoices = (
        db.query(Invoice)
        .filter(Invoice.issue_date >= year_start, Invoice.issue_date <= year_end)
        .all()
    )
    bank_docs = (
        db.query(Document)
        .filter(Document.category == "bankkivonat")
        .all()
    )

    inv_by_cm: dict[tuple[int, int], list[Invoice]] = {}
    for inv in invoices:
        key = (inv.client_id, inv.issue_date.month)
        inv_by_cm.setdefault(key, []).append(inv)

    bank_by_cm: dict[tuple[int, int], int] = {}
    for d in bank_docs:
        if d.created_at and d.created_at.year == year:
            key = (d.client_id, d.created_at.month)
            bank_by_cm[key] = bank_by_cm.get(key, 0) + 1

    rows = []
    for cl in clients:
        months = []
        for m in range(1, 13):
            cm_invs = inv_by_cm.get((cl.id, m), [])
            total_inv = len(cm_invs)
            missing_docs = sum(1 for i in cm_invs if i.document_id is None)
            unexported = sum(1 for i in cm_invs if not i.exported_to_rlb)
            bank_cnt = bank_by_cm.get((cl.id, m), 0)
            saved = closing_map.get((cl.id, m))

            if saved:
                effective_status = saved.status
                bank_ok = saved.bank_statement_ok or bank_cnt > 0
                notes = saved.notes
            else:
                bank_ok = bank_cnt > 0
                notes = None
                if total_inv == 0 and bank_cnt == 0:
                    effective_status = "ures"
                elif missing_docs > 0 or not bank_ok:
                    effective_status = "hianyos"
                elif unexported == 0 and total_inv > 0:
                    effective_status = "lezarva"
                else:
                    effective_status = "feltoltve"

            months.append(
                {
                    "month": m,
                    "status": effective_status,
                    "invoice_count": total_inv,
                    "missing_doc_count": missing_docs,
                    "unexported_rlb_count": unexported,
                    "bank_statement_count": bank_cnt,
                    "bank_statement_ok": bank_ok,
                    "notes": notes,
                }
            )

        rows.append(
            {
                "client_id": cl.id,
                "client_name": cl.name,
                "tax_number": cl.tax_number,
                "portal_token": cl.portal_token,
                "bookkeeping_type": cl.bookkeeping_type,
                "months": months,
            }
        )

    return {"year": year, "rows": rows}


@router.put("/{client_id}/{year}/{month}")
def update_monthly_closing(
    client_id: int,
    year: int,
    month: int,
    payload: ClosingUpdateRequest,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    if month < 1 or month > 12:
        raise HTTPException(status_code=400, detail="Érvénytelen hónap (1–12).")
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Ügyfél nem található.")

    rec = (
        db.query(MonthlyClosing)
        .filter(
            MonthlyClosing.client_id == client_id,
            MonthlyClosing.year == year,
            MonthlyClosing.month == month,
        )
        .first()
    )
    if not rec:
        rec = MonthlyClosing(
            client_id=client_id,
            year=year,
            month=month,
            status=payload.status,
            bank_statement_ok=bool(payload.bank_statement_ok),
            notes=payload.notes,
        )
        db.add(rec)
    else:
        rec.status = payload.status
        if payload.bank_statement_ok is not None:
            rec.bank_statement_ok = payload.bank_statement_ok
        if payload.notes is not None:
            rec.notes = payload.notes

    db.commit()
    db.refresh(rec)
    return {
        "client_id": rec.client_id,
        "year": rec.year,
        "month": rec.month,
        "status": rec.status,
        "bank_statement_ok": rec.bank_statement_ok,
        "notes": rec.notes,
    }


@router.post("/{client_id}/{year}/{month}/request")
def request_month_materials(
    client_id: int,
    year: int,
    month: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if month < 1 or month > 12:
        raise HTTPException(status_code=400, detail="Érvénytelen hónap.")
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Ügyfél nem található.")

    start_d = date(year, month, 1)
    end_d = date(year, month, monthrange(year, month)[1])
    missing = (
        db.query(Invoice)
        .filter(
            Invoice.client_id == client_id,
            Invoice.issue_date >= start_d,
            Invoice.issue_date <= end_d,
            Invoice.document_id.is_(None),
        )
        .order_by(Invoice.issue_date.asc())
        .all()
    )

    lines = [
        f"• {inv.invoice_number} ({inv.partner_name}, {inv.gross_amount} {inv.currency}, kelt: {inv.issue_date})"
        for inv in missing[:15]
    ]
    inv_block = (
        f"\nHiányzó számlaképek ({len(missing)} db):\n" + "\n".join(lines)
        if missing
        else "\nMinden számlakép megérkezett erre a hónapra."
    )
    body = (
        f"Kedves {client.contact_name or client.name}!\n"
        f"Kérjük a(z) {year}. {month:02d}. havi könyvelési anyagok pótlását a portálon:{inv_block}\n"
        f"• Kérjük, a(z) {year}. {month:02d}. havi bankkivonatot (PDF/CSV – OTP, Wise, Revolut stb.) is töltsd fel, ha még nem történt meg!"
    )

    msg = Message(
        client_id=client_id,
        sender_role="accountant",
        sender_name=current_user.full_name,
        body=body,
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return {"id": msg.id, "message": f"Havi bekérés elküldve ({year}.{month:02d}) a portálra!"}
