"""Irány (vevő/szállító) és devizanem javítása egy valódi RLB-fájl alapján.

A korábbi import egyetlen alapértelmezett irányt használt, ezért a szállítói
(STATUSZ = 'S') számlák is vevőiként kerültek be, és néhány sornál a devizanem
elromlott. Ez a szkript a valódi fájl STATUSZ / DEVNEM mezőiből javít, törlés
nélkül. Száraz próba az alapértelmezés.

    python - --file /mnt/rlb/.../Vevoszal.DBF --client-id 2 [--apply]
"""
from __future__ import annotations

import argparse
import os
import struct
import sys

if "/app" not in sys.path:
    sys.path.insert(0, os.environ.get("APP_DIR", "/app"))

from app.database import SessionLocal  # noqa: E402
from app.models import Invoice  # noqa: E402


def read_dbf(path: str) -> list[dict]:
    d = open(path, "rb").read()
    hl = struct.unpack("<H", d[8:10])[0]
    rl = struct.unpack("<H", d[10:12])[0]
    n = struct.unpack("<I", d[4:8])[0]
    fields = []
    off = 32
    while off < hl - 1 and d[off:off + 1] != b"\x0d":
        s = d[off:off + 32]
        fields.append((s[:11].split(b"\x00")[0].decode(), s[11:12].decode(), s[16], s[17]))
        off += 32
    rows = []
    pos = hl
    for _ in range(n):
        raw = d[pos:pos + rl]
        p = 1
        row = {}
        for name, ftype, length, _dec in fields:
            value = raw[p:p + length]
            p += length
            row[name] = value.decode("cp1250").strip() if ftype in ("C", "N") else value
        rows.append(row)
        pos += rl
    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", required=True)
    parser.add_argument("--client-id", type=int, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    rows = read_dbf(args.file)
    db = SessionLocal()
    try:
        invoices = db.query(Invoice).filter(Invoice.client_id == args.client_id).all()
        by_number = {inv.invoice_number: inv for inv in invoices}

        planned = []
        missing = 0
        for row in rows:
            number = row["BIZSZAM"].strip()
            inv = by_number.get(number)
            if inv is None:
                missing += 1
                continue
            want_direction = "OUTBOUND" if row["STATUSZ"] == "V" else "INBOUND"
            currency = (row["DEVNEM"] or "HUF").upper()[:3] or "HUF"
            if inv.direction != want_direction:
                planned.append((inv, "direction", inv.direction, want_direction))
            if inv.currency.upper()[:3] != currency:
                planned.append((inv, "currency", inv.currency, currency))

        counts: dict[str, int] = {}
        for _inv, field, _old, _new in planned:
            counts[field] = counts.get(field, 0) + 1
        print(f"forras_sorok={len(rows)} talalt_szamla={len(rows) - missing} hianyzo={missing}")
        print("valtozasok", counts)
        for inv, field, old, new in planned[:5]:
            print(f"  pelda: {inv.invoice_number} {field}: {old!r} -> {new!r}")

        if not args.apply:
            print("eredmeny=DRY_RUN")
            return 0

        for inv, field, _old, new in planned:
            setattr(inv, field, new)
        db.commit()
        print("eredmeny=APPLIED")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
