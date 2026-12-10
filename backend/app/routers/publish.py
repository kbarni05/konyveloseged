"""Jóváhagyott bizonylat átemelése a NAS RLB-mappájába.

A bankkivonat a cég mappájába kerül: <ceg>/bankkivonat/<év-hó>/<bank>_<időszak>_kivonat.pdf
Ha a cég még nem azonosítható (nincs adószám), a fájl a
bankkivonat/_azonositatlan/<év-hó>/ alá kerül, hogy ne vesszen el.
"""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import audit
from app.config import settings
from app.database import get_db
from app.deps import get_current_user
from app.models import Client, Document, User
from app.services.bank_identity import (
    extract_identity,
    find_client,
    normalize_account,
    normalize_name,
)

router = APIRouter(prefix="/api/documents", tags=["Bizonylatok"])

MOUNT = os.environ.get("RLB_NAS_MOUNT", "/mnt/rlb")


class NewClient(BaseModel):
    name: str
    tax_number: Optional[str] = None
    bank_account: Optional[str] = None


class PublishRequest(BaseModel):
    client_id: Optional[int] = None
    new_client: Optional[NewClient] = None
    period: Optional[str] = None  # YYYY-MM felülírás


def _read_text(path: Path) -> str:
    if path.suffix.lower() != ".pdf":
        return ""
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception:  # noqa: BLE001 - a szöveg csak kiegészítő információ
        return ""


def _company_dir(root: Path, tax_number: str, rlb_folder: str | None = None) -> Optional[Path]:
    """A cégmappa megkeresése az adószám alapján.

    Az RLB mappanév az adószám első 6 jegye (pl. 10202102-2-41 -> 102021), de
    előfordul 8 jegyű és teljes alak is, ezért mindhárommal próbálkozunk.
    """
    digits = re.sub(r"\D", "", tax_number or "")
    if not digits:
        return None
    candidates = [rlb_folder] if rlb_folder else []
    candidates += [digits[:6], digits[:8], digits]
    # A kettős könyvviteli fa az elsődleges: ugyanaz az adószám több fában is
    # szerepelhet (RLBBER = egyszeres), azt nem akarjuk kiválasztani.
    roots = [root / "RLBKETTOS"] + [d for d in root.iterdir() if d.is_dir() and d.name != "RLBKETTOS"]
    for prefix in candidates:
        if not prefix:
            continue
        for base in roots:
            hit = base / prefix
            if hit.is_dir():
                return hit
    return None


def _unique(target: Path) -> Path:
    if not target.exists():
        return target
    for index in range(2, 100):
        alt = target.with_name(f"{target.stem}_{index}{target.suffix}")
        if not alt.exists():
            return alt
    raise HTTPException(status_code=409, detail="Nem sikerült szabad fájlnevet találni.")



def _target_path(client: "Client", doc: Document, identity: dict) -> Path:
    """A célútvonal kiszámítása (a jóváhagyás és az előnézet ugyanezt használja)."""
    root = Path(MOUNT)
    company = _company_dir(root, client.tax_number, client.rlb_folder)
    base = company if company is not None else root / "bankkivonat" / "_azonositatlan"
    suffix = Path(doc.stored_filename).suffix.lower() or ".pdf"

    if doc.category == "bankkivonat":
        month = identity.get("period") or "ismeretlen"
        target_dir = base / "bankkivonat" / month if company is not None else base / month
        bank = (doc.bank_source or "bank").strip().replace(" ", "")[:20] or "bank"
        start, end = identity.get("period_from"), identity.get("period_to")
        stem = f"{bank}_{start}_{end}" if start and end else f"{bank}_{month}"
        return target_dir / f"{stem}_kivonat{suffix}"

    month = doc.created_at.strftime("%Y-%m") if doc.created_at else "ismeretlen"
    target_dir = (
        base / "szamlak" / month if company is not None else base / "szamlak" / month
    )
    stem = Path(doc.original_filename).stem[:60] or "bizonylat"
    return target_dir / f"{stem}{suffix}"


@router.post("/{document_id}/publish")
def publish_document(
    document_id: int,
    payload: PublishRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if doc is None:
        raise HTTPException(status_code=404, detail="Bizonylat nem található.")

    source = Path(settings.upload_dir) / doc.stored_filename
    if not source.is_file():
        raise HTTPException(status_code=404, detail="A fájl nem található a lemezen.")

    identity = extract_identity(_read_text(source))
    if payload.period:
        identity["period"] = payload.period

    client: Optional[Client] = None
    if payload.client_id is not None:
        client = db.query(Client).filter(Client.id == payload.client_id).first()
        if client is None:
            raise HTTPException(status_code=404, detail="Az ügyfél nem található.")
    elif payload.new_client is not None:
        account = normalize_account(payload.new_client.bank_account) or identity.get("account")
        existing = (
            db.query(Client).filter(Client.bank_account == account).first() if account else None
        )
        if existing is not None:
            raise HTTPException(
                status_code=409,
                detail=f"Ezzel a számlaszámmal már létezik ügyfél: {existing.name}.",
            )
        client = Client(
            name=payload.new_client.name.strip(),
            tax_number=(payload.new_client.tax_number or "").strip() or "00000000-0-00",
            bank_account=account,
        )
        db.add(client)
        db.flush()
    else:
        raise HTTPException(
            status_code=422,
            detail="Válaszd ki a meglévő ügyfelet, vagy add meg az új ügyfél adatait.",
        )

    # Tanulás: csak akkor rögzítjük a számlaszámot, ha a tulajdonos neve is
    # egyezik — különben egy rossz céghez kötött kivonat elrontaná a későbbi
    # azonosítást.
    if (
        identity.get("account")
        and not client.bank_account
        and normalize_name(identity.get("owner_name")) == normalize_name(client.name)
    ):
        client.bank_account = identity["account"]

    company = _company_dir(Path(MOUNT), client.tax_number, client.rlb_folder)
    target = _target_path(client, doc, identity)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target = _unique(target)
        shutil.copy2(source, target)
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Nem sikerült a NAS-ra írni: {exc}") from exc

    doc.notes = (doc.notes or "") + f"\nRLB: {target}"
    db.commit()
    audit.record(
        db,
        action="document_published",
        actor=current_user.email,
        object_type="document",
        object_id=str(document_id),
        detail={"client_id": client.id, "path": str(target)},
    )
    return {
        "document_id": document_id,
        "client_id": client.id,
        "client_name": client.name,
        "company_dir": str(company) if company is not None else None,
        "path": str(target),
        "identity": identity,
        "identified": company is not None,
    }


@router.get("/{document_id}/suggest-client")
def suggest_client(
    document_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if doc is None:
        raise HTTPException(status_code=404, detail="Bizonylat nem található.")
    source = Path(settings.upload_dir) / doc.stored_filename
    identity = extract_identity(_read_text(source)) if source.is_file() else {}
    client, reason = find_client(db, identity.get("account"), identity.get("owner_name"))

    # Előnézet: mit tartalmaz a fájl, és hova kerülne.
    preview = None
    if source.is_file() and doc.category == "bankkivonat":
        try:
            from app.services.bank_parser import parse_bank_statement

            parsed = parse_bank_statement(
                source.read_bytes(), doc.original_filename, bank_hint=doc.bank_source or ""
            )
            preview = {
                "kind": "bankkivonat",
                "bank": parsed.get("detected_bank"),
                "format": parsed.get("format"),
                "transactions": parsed.get("transaction_count"),
                "credit": parsed.get("total_credit"),
                "debit": parsed.get("total_debit"),
                "net": parsed.get("net_change"),
                "period": identity.get("period"),
                "account": identity.get("account"),
                "owner": identity.get("owner_name"),
                "first_rows": parsed.get("transactions", [])[:5],
            }
        except Exception:  # noqa: BLE001 - az előnézet nem buktathatja a kérést
            preview = None

    target = None
    if client is not None:
        company = _company_dir(Path(MOUNT), client.tax_number, client.rlb_folder)
        target = str(_target_path(client, doc, identity))
        if preview is not None:
            preview["target"] = target
            preview["identified"] = company is not None

    return {
        "identity": identity,
        "preview": preview,
        "match": (
            {"client_id": client.id, "client_name": client.name, "reason": reason}
            if client is not None
            else None
        ),
        "reason": reason,
    }


@router.post("/{document_id}/unpublish")
def unpublish_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """A jóváhagyás visszavonása: a NAS-ra másolt fájl törlése.

    Csak a saját magunk által írt másolatot törli, és csak akkor, ha az a
    beállított RLB-mounton belül van — a könyvelési fájlokhoz nem nyúl.
    """
    doc = db.query(Document).filter(Document.id == document_id).first()
    if doc is None:
        raise HTTPException(status_code=404, detail="Bizonylat nem található.")

    lines = (doc.notes or "").splitlines()
    markers = [line for line in lines if line.startswith("RLB: ")]
    if not markers:
        raise HTTPException(status_code=409, detail="Ez a bizonylat nincs áthelyezve.")
    path = Path(markers[-1][len("RLB: "):].strip())

    root = Path(MOUNT).resolve()
    removed = False
    try:
        target = path.resolve()
        if root not in target.parents:
            raise HTTPException(status_code=400, detail="A fájl az RLB-mounton kívül van.")
        if target.is_file():
            target.unlink()
            removed = True
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Nem sikerült törölni: {exc}") from exc

    doc.notes = "\n".join(line for line in lines if not line.startswith("RLB: ")) or None
    db.commit()
    audit.record(
        db,
        action="document_unpublished",
        actor=current_user.email,
        object_type="document",
        object_id=str(document_id),
        detail={"path": str(path), "removed": removed},
    )
    return {"document_id": document_id, "path": str(path), "removed": removed}
