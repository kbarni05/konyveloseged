"""Cégnevek és adószámok kiolvasása az osafej.DBF fejlécéből.

Az RLB mappanév belső azonosító (pl. 102021), NEM az adószám. A valódi cégnevet
és adószámot az OSAP-bevallás fejléce (osafej.DBF: SZNEV, SZADOSZ) tartalmazza.
"""
from __future__ import annotations

import argparse
import os
import struct
import sys
from pathlib import Path

if "/app" not in sys.path:
    sys.path.insert(0, os.environ.get("APP_DIR", "/app"))

from app.database import SessionLocal  # noqa: E402
from app.models import Client  # noqa: E402


def first_row(path: Path) -> dict:
    data = path.read_bytes()
    if len(data) < 32:
        return {}
    hl = struct.unpack("<H", data[8:10])[0]
    rl = struct.unpack("<H", data[10:12])[0]
    fields, off = [], 32
    while off < hl - 1 and data[off:off + 1] != b"\x0d":
        d = data[off:off + 32]
        fields.append((d[:11].split(b"\x00")[0].decode("ascii", "ignore"), d[11:12].decode(), d[16]))
        off += 32
    raw, pos, row = data[hl:hl + rl], 1, {}
    for name, ftype, length in fields:
        value = raw[pos:pos + length]
        pos += length
        row[name] = value.decode("cp1250", "ignore").strip() if ftype in ("C", "N") else value
    return row


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="/mnt/rlb/RLBKETTOS")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        found = renamed = 0
        for folder in sorted(Path(args.root).iterdir()):
            if not folder.is_dir() or not folder.name.isdigit():
                continue
            osafej = folder / "osafej.DBF"
            if not osafej.is_file():
                continue
            try:
                row = first_row(osafej)
            except Exception:  # noqa: BLE001
                continue
            name = (row.get("SZNEV") or "").strip()
            tax = (row.get("SZADOSZ") or "").strip()
            if not name:
                continue
            found += 1
            client = (
                db.query(Client).filter(Client.rlb_folder == folder.name).first()
                or db.query(Client).filter(Client.tax_number == folder.name).first()
            )
            if client is None:
                continue
            if client.name != name or (tax and client.tax_number != tax):
                client.name = name
                if tax:
                    client.tax_number = tax
                client.rlb_folder = folder.name
                renamed += 1
                if args.apply:
                    db.commit()
        print(f"nevvel_rendelkezo_mappa={found} frissitett_ugyfel={renamed}")
        print("eredmeny=" + ("APPLIED" if args.apply else "DRY_RUN"))
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
