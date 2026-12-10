"""Meglévő számlasorok javítása egy valódi RLB-fájl alapján.

A mezőleképezés javítása előtt importált sorokban hiányosak lehetnek az összegek
(például nettó = 0). Ez a szkript NEM töröl és NEM hoz létre ügyfél-számlákat a
cél ügyfélnél: a valódi DBF-et egy ideiglenes ügyfélbe importálja (a már tesztelt
importőrrel), majd számlaszám szerint frissíti a cél ügyfél meglévő sorait.

Használat a backend konténerben:

    python scripts/repair_from_rlb.py --file /mnt/rlb/RLBKETTOS/102021/Vevoszal.DBF \
        --client-id 2                # száraz próba, semmit nem ír
    python scripts/repair_from_rlb.py ... --apply

A száraz próba kiírja, hány sor és mely mezők változnának, öt példával.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# A szkript stdinről is futtatható (docker exec -i … python -), ezért nem
# támaszkodunk a __file__ útvonalára: a /app a PYTHONPATH-ban van.
if "/app" not in sys.path:
    sys.path.insert(0, os.environ.get("APP_DIR", "/app"))

from app.database import SessionLocal  # noqa: E402
from app.models import Client, Invoice  # noqa: E402
from app.services.rlb_importer import import_rlb_dbf_invoices  # noqa: E402

REPAIRABLE_FIELDS = (
    "net_amount",
    "vat_amount",
    "gross_amount",
    "partner_name",
    "partner_tax_number",
    "issue_date",
    "delivery_date",
    "payment_due_date",
    "currency",
    "exchange_rate",
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", required=True, help="valódi RLB DBF útvonala")
    parser.add_argument("--client-id", type=int, required=True, help="cél ügyfél azonosítója")
    parser.add_argument("--direction", default="OUTBOUND", choices=["OUTBOUND", "INBOUND"])
    parser.add_argument("--apply", action="store_true", help="tényleges írás (enélkül csak próba)")
    args = parser.parse_args()

    data = Path(args.file).read_bytes()
    db = SessionLocal()
    temp_client = None
    try:
        target_client = db.query(Client).filter(Client.id == args.client_id).first()
        if not target_client:
            print(f"HIBA: nincs ilyen ügyfél: {args.client_id}")
            return 2

        temp_client = Client(
            name="__RLB_REPAIR_TEMP__",
            tax_number="00000000-0-00",
            bookkeeping_type=target_client.bookkeeping_type,
        )
        db.add(temp_client)
        db.commit()
        db.refresh(temp_client)

        result = import_rlb_dbf_invoices(
            db=db,
            client=temp_client,
            data=data,
            filename=Path(args.file).name,
            default_direction=args.direction,
            mark_as_booked=False,
        )
        print(f"forras_import: rekord={result['total_records']} letrehozva={result['created_count']}")

        source = {
            inv.invoice_number: inv
            for inv in db.query(Invoice).filter(Invoice.client_id == temp_client.id).all()
        }
        targets = db.query(Invoice).filter(Invoice.client_id == args.client_id).all()
        print(f"cel_ugyfel: {args.client_id} sorok={len(targets)} forras_szamlak={len(source)}")

        matched = 0
        changed_rows = 0
        changes: list[tuple[str, str, object, object]] = []
        for inv in targets:
            src = source.get(inv.invoice_number)
            if not src:
                continue
            matched += 1
            row_changed = False
            for field in REPAIRABLE_FIELDS:
                old, new = getattr(inv, field), getattr(src, field)
                if old != new:
                    changes.append((inv.invoice_number, field, old, new))
                    row_changed = True
                    if args.apply:
                        setattr(inv, field, new)
            if row_changed:
                changed_rows += 1

        print(f"egyezo_szlaszam={matched} valtozo_sor={changed_rows} valtozo_mezo={len(changes)}")
        for inv_no, field, old, new in changes[:5]:
            print(f"  pelda: {inv_no} {field}: {old!r} -> {new!r}")

        if not args.apply:
            db.rollback()
            print("eredmeny=DRY_RUN (nem tortent iras)")
            return 0

        db.commit()
        print("eredmeny=PREPARED_COMMIT")
        return 0
    finally:
        # Az ideiglenes ügyfelet minden esetben eltakarítjuk (a számlái kaszkádolódnak).
        try:
            db.rollback()
            if temp_client is not None and temp_client.id:
                obj = db.query(Client).filter(Client.id == temp_client.id).first()
                if obj is not None:
                    db.delete(obj)
                    db.commit()
                    print("takaritas=ideiglenes_ugyfel_torolve")
        finally:
            db.close()


if __name__ == "__main__":
    raise SystemExit(main())
