"""A NAS RLB-fáján található cégmappák feltérképezése.

Minden cégmappa neve az adószám első 8 jegye. A cégnév a mappa saját nyilvántartó
táblájában lehet; ezt próbáljuk kiolvasni, hogy az importáláskor legyen értelmes
ügyfélnév, ne csak egy szám.

    python - --root /mnt/rlb [--limit 10] [--json]
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import sys
from pathlib import Path

if "/app" not in sys.path:
    sys.path.insert(0, os.environ.get("APP_DIR", "/app"))

NAME_TABLES = ("Torzs.DBF", "Ceg.DBF", "Cegtorzs.DBF", "Partner.DBF", "Vevo.DBF", "Rlbke.DBF")


def read_dbf_rows(path: Path, limit: int = 5) -> list[dict]:
    data = path.read_bytes()
    if len(data) < 32:
        return []
    header_len = struct.unpack("<H", data[8:10])[0]
    record_len = struct.unpack("<H", data[10:12])[0]
    count = struct.unpack("<I", data[4:8])[0]
    fields = []
    offset = 32
    while offset < header_len - 1 and data[offset:offset + 1] != b"\x0d":
        desc = data[offset:offset + 32]
        fields.append((desc[:11].split(b"\x00")[0].decode("ascii", "ignore"), desc[11:12].decode("ascii", "ignore"), desc[16]))
        offset += 32
    rows = []
    pos = header_len
    for _ in range(min(count, limit)):
        raw = data[pos:pos + record_len]
        cursor, row = 1, {}
        for name, ftype, length in fields:
            value = raw[cursor:cursor + length]
            cursor += length
            if ftype in ("C", "N"):
                row[name] = value.decode("cp1250", "ignore").strip()
            elif ftype == "L":
                row[name] = value == b"T"
        rows.append(row)
        pos += record_len
    return rows


def company_name(folder: Path) -> str | None:
    for table in NAME_TABLES:
        candidate = folder / table
        if not candidate.is_file():
            continue
        try:
            for row in read_dbf_rows(candidate):
                name = (row.get("NEV") or row.get("CEGNEV") or row.get("PARTNEV") or "").strip()
                if name:
                    return name
        except Exception:  # noqa: BLE001 - hibás tábla nem állít meg
            continue
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="/mnt/rlb")
    parser.add_argument("--limit", type=int, default=0, help="csak az első N mappa")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    root = Path(args.root)
    companies = []
    for kind_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        if kind_dir.name.lower().startswith("bankkivonat"):
            continue
        for folder in sorted(p for p in kind_dir.iterdir() if p.is_dir()):
            if not folder.name.isdigit():
                continue
            companies.append(
                {
                    "tax_prefix": folder.name,
                    "path": str(folder),
                    "bookkeeping_type": "egyszeres" if "egy" in kind_dir.name.lower() else "kettos",
                    "name": company_name(folder),
                }
            )
            if args.limit and len(companies) >= args.limit:
                break
        if args.limit and len(companies) >= args.limit:
            break

    if args.json:
        print(json.dumps(companies, ensure_ascii=False))
    else:
        with_name = sum(1 for c in companies if c["name"])
        print(f"mappak={len(companies)} nevvel={with_name}")
        for c in companies[:8]:
            print(f"  {c['tax_prefix']}  {c['bookkeeping_type']:9}  {c['name'] or '(nincs név)'}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
