"""Ügyfelek importálása az RLB kettős könyvviteli mappáiból.

Minden /mnt/rlb/RLBKETTOS/<adószám-prefix> mappából egy ügyfél lesz, a mappanév
adószám-prefixszel. A cég nevét a fájból nem lehet kiolvasni (a név a kettos.DBC
konténerben van), ezért helyőrző nevet kap, amit később át lehet írni.

    python - --root /mnt/rlb/RLBKETTOS            # száraz próba
    python - --root /mnt/rlb/RLBKETTOS --apply
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

if "/app" not in sys.path:
    sys.path.insert(0, os.environ.get("APP_DIR", "/app"))

from app.database import SessionLocal  # noqa: E402
from app.models import Client  # noqa: E402


def digits(value: str) -> str:
    return re.sub(r"\D", "", value or "")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="/mnt/rlb/RLBKETTOS")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--name-template", default="Adószám {prefix}")
    args = parser.parse_args()

    root = Path(args.root)
    if not root.is_dir():
        print(f"HIBA: nincs ilyen mappa: {root}")
        return 2

    folders = sorted(p.name for p in root.iterdir() if p.is_dir() and p.name.isdigit())
    print(f"mappak={len(folders)}")

    db = SessionLocal()
    try:
        existing = {digits(c.tax_number)[:8] for c in db.query(Client).all() if c.tax_number}
        created = skipped = 0
        preview = []
        for prefix in folders:
            if prefix in existing:
                skipped += 1
                continue
            name = args.name_template.format(prefix=prefix)
            preview.append((prefix, name))
            if args.apply:
                db.add(Client(name=name, tax_number=prefix, bookkeeping_type="kettos"))
                existing.add(prefix)
            created += 1
        if args.apply:
            db.commit()
        print(f"letrehozando={created} kihagyott_mar_van={skipped}")
        for prefix, name in preview[:5]:
            print(f"  pelda: {prefix} -> {name}")
        print("eredmeny=" + ("APPLIED" if args.apply else "DRY_RUN"))
        print(f"osszes_ugyfel_most={db.query(Client).count()}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
