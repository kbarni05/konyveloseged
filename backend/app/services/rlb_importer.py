import os
import struct
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models import Client, Invoice
from app.services.rlb_exporter import EGYSZERES_FIELDS, KETTOS_FIELDS

# RLB DBF language driver byte -> Python codec
DBF_CODEPAGE_MAP = {
    0xC8: "cp1250",  # Windows EE (RLB alapértelmezett)
    0x64: "cp852",   # DOS EE
    0x65: "cp866",
    0x03: "cp1252",
    0x00: "cp1250",
}

RLB_PAY_CODE_TO_NAV = {
    "1": "CASH",
    "2": "TRANSFER",
    "3": "COD",
    "5": "CARD",
    "KP": "CASH",
    "KÉSZPÉNZ": "CASH",
    "ÁTUTALÁS": "TRANSFER",
    "ATUTALAS": "TRANSFER",
    "KÁRTYA": "CARD",
    "BANKKÁRTYA": "CARD",
}


@dataclass
class DbfFieldSpec:
    name: str
    ftype: str
    length: int
    decimals: int


@dataclass
class ParsedDbf:
    version: int
    codepage_byte: int
    encoding: str
    num_records: int
    header_len: int
    record_len: int
    fields: list[DbfFieldSpec]
    records: list[dict[str, Any]]


def read_dbf_bytes(data: bytes, encoding_override: Optional[str] = None) -> ParsedDbf:
    """
    Valódi dBase III+ / IV / Visual FoxPro .DBF bináris olvasó (cp1250/cp852 támogatással).
    """
    if len(data) < 33:
        raise ValueError("Érvénytelen DBF fájl: túl rövid fejléc.")

    version, _y, _m, _d, num_records, header_len, record_len = struct.unpack("<BBBBIHH", data[:12])
    codepage_byte = data[29]
    encoding = encoding_override or DBF_CODEPAGE_MAP.get(codepage_byte, "cp1250")

    fields: list[DbfFieldSpec] = []
    pos = 32
    while pos < header_len - 1 and pos + 32 <= len(data):
        if data[pos] == 0x0D:
            break
        raw_name = data[pos : pos + 11].split(b"\x00", 1)[0]
        name = raw_name.decode("ascii", errors="ignore").strip().upper()
        ftype = chr(data[pos + 11]).upper()
        length = data[pos + 16]
        decimals = data[pos + 17]
        if name:
            fields.append(DbfFieldSpec(name=name, ftype=ftype, length=length, decimals=decimals))
        pos += 32

    records: list[dict[str, Any]] = []
    rec_start = header_len
    for i in range(num_records):
        offset = rec_start + i * record_len
        if offset + record_len > len(data):
            break
        flag = data[offset : offset + 1]
        if flag == b"*":  # Törölt rekord kihagyása
            continue
        if flag == b"\x1A":  # EOF
            break

        row: dict[str, Any] = {}
        f_pos = offset + 1
        for f in fields:
            raw_val = data[f_pos : f_pos + f.length]
            f_pos += f.length
            row[f.name] = _decode_dbf_value(raw_val, f, encoding)
        records.append(row)

    return ParsedDbf(
        version=version,
        codepage_byte=codepage_byte,
        encoding=encoding,
        num_records=len(records),
        header_len=header_len,
        record_len=record_len,
        fields=fields,
        records=records,
    )


def _decode_dbf_value(raw: bytes, field: DbfFieldSpec, encoding: str) -> Any:
    if field.ftype == "C":
        return raw.decode(encoding, errors="replace").strip()
    if field.ftype == "D":
        s = raw.decode("ascii", errors="ignore").strip()
        if len(s) == 8 and s.isdigit():
            try:
                return date(int(s[:4]), int(s[4:6]), int(s[6:8]))
            except ValueError:
                return None
        return None
    if field.ftype in ("N", "F"):
        s = raw.decode("ascii", errors="ignore").strip().replace(",", ".")
        if not s:
            return Decimal("0")
        try:
            return Decimal(s)
        except InvalidOperation:
            return Decimal("0")
    if field.ftype == "L":
        ch = raw.decode("ascii", errors="ignore").strip().upper()
        return ch in ("T", "Y", "1", "I")
    if field.ftype in ("I", "+"):
        # 4-byte little-endian signed integer (Visual FoxPro). Decoding it as
        # text produced raw byte garbage such as b"\x01\x00\x00\x00".
        return struct.unpack("<i", raw[:4].ljust(4, b"\x00"))[0]
    if field.ftype in ("B", "O"):
        return struct.unpack("<d", raw[:8].ljust(8, b"\x00"))[0]
    if field.ftype == "Y":
        # Currency: 8-byte integer scaled by 10^4.
        return Decimal(struct.unpack("<q", raw[:8].ljust(8, b"\x00"))[0]) / Decimal(10000)
    if field.ftype in ("T", "@"):
        # Julian day + milliseconds since midnight. Anything that does not land
        # in a plausible calendar range is treated as "no value" instead of
        # poisoning the import (a live file produced year 11446 that way).
        if field.length != 8 or len(raw) < 8:
            return None
        try:
            days, millis = struct.unpack("<ii", raw[:8])
        except struct.error:
            return None
        if not days:
            return None
        try:
            ordinal = date(4713, 1, 1).toordinal() + days - 1
            value = datetime.fromordinal(ordinal) + timedelta(milliseconds=int(millis))
        except (ValueError, OverflowError):
            return None
        if not (1900 <= value.year <= 2100):
            return None
        return value
    return raw.decode(encoding, errors="replace").strip()


def inspect_dbf_schema(data: bytes, filename: str = "sample.dbf") -> dict[str, Any]:
    """
    Visszaadja a feltöltött vagy NAS-on lévő RLB DBF pontos sémáját, mintarekordjait,
    és összeveti a saját RLB-exportőr sémájával.
    """
    parsed = read_dbf_bytes(data)

    kettos_map = {n: (t, l, d) for n, t, l, d in KETTOS_FIELDS}
    egyszeres_map = {n: (t, l, d) for n, t, l, d in EGYSZERES_FIELDS}

    fields_out = []
    for f in parsed.fields:
        fields_out.append(
            {
                "name": f.name,
                "type": f.ftype,
                "length": f.length,
                "decimals": f.decimals,
                "matches_kettos": kettos_map.get(f.name) == (f.ftype, f.length, f.decimals),
                "matches_egyszeres": egyszeres_map.get(f.name) == (f.ftype, f.length, f.decimals),
            }
        )

    actual_names = {f.name for f in parsed.fields}
    kettos_missing = sorted(set(kettos_map.keys()) - actual_names)
    extra_fields = sorted(actual_names - set(kettos_map.keys()))

    sample_rows = []
    for rec in parsed.records[:5]:
        sample_rows.append(
            {
                k: (v.isoformat() if isinstance(v, date) else str(v) if isinstance(v, Decimal) else v)
                for k, v in rec.items()
            }
        )

    return {
        "filename": filename,
        "dbf_version": f"0x{parsed.version:02X}",
        "codepage_byte": f"0x{parsed.codepage_byte:02X}",
        "encoding": parsed.encoding,
        "record_count": parsed.num_records,
        "header_len": parsed.header_len,
        "record_len": parsed.record_len,
        "fields": fields_out,
        "diff_vs_kettos": {
            "missing_in_file": kettos_missing,
            "extra_in_file": extra_fields,
        },
        "sample_rows": sample_rows,
    }


def _pick(row: dict[str, Any], *aliases: str) -> Any:
    for key in aliases:
        if key in row and row[key] not in (None, ""):
            return row[key]
    return None


def _parse_any_date(val: Any) -> Optional[date]:
    if isinstance(val, date):
        return val
    if not val:
        return None
    s = str(val).strip().replace(".", "-").replace("/", "-")
    for fmt in ("%Y-%m-%d", "%Y%m%d"):
        try:
            return datetime.strptime(s[:10], fmt).date()
        except ValueError:
            continue
    return None


def _to_decimal(val: Any, default: str = "0.00") -> Decimal:
    if isinstance(val, Decimal):
        return val
    if val is None or val == "":
        return Decimal(default)
    try:
        return Decimal(str(val).replace(" ", "").replace(",", "."))
    except InvalidOperation:
        return Decimal(default)


def import_rlb_dbf_invoices(
    db: Session,
    client: Client,
    data: bytes,
    filename: str = "import.dbf",
    default_direction: str = "OUTBOUND",
    mark_as_booked: bool = True,
) -> dict[str, Any]:
    """
    Valódi RLB DBF számlaállomány beolvasása és összevetése a NAV számlákkal.
    - Ha a számla már létezik (pl. NAV-ból szinkronizáltuk), megjelöli RLB-ben könyveltként.
    - Ha új, létrehozza `source='rlb_import'` forrással.
    """
    parsed = read_dbf_bytes(data)
    created = 0
    matched_nav = 0
    skipped = 0
    now = datetime.now(timezone.utc)

    # Fájlnév alapján irány tipp, ha nincs IRANY mező
    fname_upper = filename.upper()
    inferred_dir = default_direction
    if "SZALL" in fname_upper or "BEJOVO" in fname_upper:
        inferred_dir = "INBOUND"
    elif "VEVO" in fname_upper or "KSZLAKET" in fname_upper or "KSZAMLAK" in fname_upper:
        inferred_dir = "OUTBOUND"

    for row in parsed.records:
        inv_num = _pick(row, "SZLASZAM", "SZAMLASZAM", "BIZONYLAT", "BIZSZAM", "SZAMLA", "SORSZAM")
        if not inv_num:
            skipped += 1
            continue
        inv_num = str(inv_num).strip()

        raw_dir = str(_pick(row, "IRANY", "TIPUS", "NAPLO", "STATUSZ") or "").strip().upper()
        if raw_dir in ("S", "SZ", "SZALLITO", "INBOUND", "B", "BEJOVO"):
            direction = "INBOUND"
        elif raw_dir in ("V", "VEVO", "OUTBOUND", "K", "KIMENO"):
            direction = "OUTBOUND"
        else:
            direction = inferred_dir

        issue_dt = _parse_any_date(_pick(row, "KELT", "SZAMLA_KELT", "DATUM", "BIZDAT")) or date.today()
        delivery_dt = _parse_any_date(_pick(row, "TELJ", "TELJ_DATUM", "TELJDAT")) or issue_dt
        due_dt = _parse_any_date(_pick(row, "FIZHAT", "FIZ_HAT", "HATARIDO", "ESED")) or issue_dt

        partner_name = str(_pick(row, "NEV", "PARTNER", "PARTNERNEV", "PARTNEV", "CEGNEV", "VEVO", "SZALLITO") or "RLB Partner").strip()
        partner_tax = _pick(row, "ADOSZAM", "ADOSZ", "TAXNUM")
        partner_eu_vat = _pick(row, "KADOSZAM", "EUADOSZAM")
        partner_country = str(_pick(row, "OKD", "ORSZAG", "ORSZAGKOD") or "HU")[:2].upper()
        partner_zip = _pick(row, "IRSZ", "IRSZAM")
        partner_city = _pick(row, "VAROS", "TELEPULES")
        partner_addr = _pick(row, "UTCA", "CIM")

        net = _to_decimal(_pick(row, "NETTO", "NETTO_FT", "NETTOOSSZ", "NETTOSSZ", "ALAP"))
        vat = _to_decimal(_pick(row, "AFA", "AFA_FT", "AFAOSSZ"))
        gross = _to_decimal(_pick(row, "BRUTTO", "BRUTTO_FT", "BRUTTOSSZ", "OSSZEG", "VEGOSSZEG"))
        if gross == 0 and (net != 0 or vat != 0):
            gross = net + vat

        currency = str(_pick(row, "DEVIZA", "PENZNEM", "DEV") or "HUF")[:3].upper()
        ex_rate = _to_decimal(_pick(row, "ARFOLYAM", "ARFOLY"), "1.0000")
        vat_rate = str(_pick(row, "AFAKOD", "AFA_KOD", "AFAKULCS") or "27")[:16]

        raw_pay = str(_pick(row, "FIZMOD", "FIZ_MOD") or "2").strip().upper()
        payment_method = RLB_PAY_CODE_TO_NAV.get(raw_pay, "TRANSFER")
        notes = _pick(row, "MEGJEGYZ", "MEGJEGYZES", "SZOVEG")

        existing = (
            db.query(Invoice)
            .filter(
                Invoice.client_id == client.id,
                Invoice.invoice_number == inv_num,
                Invoice.direction == direction,
            )
            .first()
        )
        if existing:
            if mark_as_booked:
                existing.exported_to_rlb = True
                existing.rlb_exported_at = existing.rlb_exported_at or now
            if notes and not existing.notes:
                existing.notes = str(notes)
            matched_nav += 1
        else:
            inv = Invoice(
                client_id=client.id,
                direction=direction,
                invoice_number=inv_num,
                issue_date=issue_dt,
                delivery_date=delivery_dt,
                payment_due_date=due_dt,
                partner_name=partner_name,
                partner_tax_number=str(partner_tax).strip() if partner_tax else None,
                partner_eu_vat=str(partner_eu_vat).strip() if partner_eu_vat else None,
                partner_country=partner_country,
                partner_zip=str(partner_zip).strip() if partner_zip else None,
                partner_city=str(partner_city).strip() if partner_city else None,
                partner_address=str(partner_addr).strip() if partner_addr else None,
                net_amount=net,
                vat_amount=vat,
                gross_amount=gross,
                currency=currency,
                exchange_rate=ex_rate,
                vat_rate=vat_rate,
                payment_method=payment_method,
                source="rlb_import",
                exported_to_rlb=mark_as_booked,
                rlb_exported_at=now if mark_as_booked else None,
                notes=str(notes) if notes else f"RLB import: {filename}",
            )
            db.add(inv)
            created += 1

    db.commit()

    return {
        "filename": filename,
        "total_records": parsed.num_records,
        "created_count": created,
        "matched_existing_count": matched_nav,
        "skipped_count": skipped,
        "encoding": parsed.encoding,
        "message": (
            f"RLB DBF import kész ({filename}): {created} új számla, "
            f"{matched_nav} meglévő NAV számla könyveltként jelölve, {skipped} kihagyva."
        ),
    }


def list_nas_dbf_files(nas_dir: str) -> list[dict[str, Any]]:
    """Listázza a NAS-on csatolt RLB könyvtárban található .DBF fájlokat (csak olvasás)."""
    if not nas_dir or not os.path.isdir(nas_dir):
        return []

    found: list[dict[str, Any]] = []
    base = os.path.abspath(nas_dir)
    for root, _dirs, files in os.walk(base):
        for fn in sorted(files):
            if fn.lower().endswith(".dbf"):
                full = os.path.join(root, fn)
                rel = os.path.relpath(full, base).replace("\\", "/")
                try:
                    st = os.stat(full)
                    found.append(
                        {
                            "relative_path": rel,
                            "filename": fn,
                            "size_bytes": st.st_size,
                            "modified_at": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(),
                        }
                    )
                except OSError:
                    continue
    return found


def resolve_nas_file(nas_dir: str, relative_path: str) -> str:
    """Biztonságos útvonalfeloldás path traversal elleni védelemmel."""
    if not nas_dir or not os.path.isdir(nas_dir):
        raise ValueError("Az RLB NAS könyvtár nincs csatolva vagy nem létezik.")
    base = os.path.abspath(nas_dir)
    target = os.path.abspath(os.path.join(base, relative_path))
    if not target.startswith(base + os.sep) and target != base:
        raise ValueError("Érvénytelen fájlútvonal.")
    if not os.path.isfile(target) or not target.lower().endswith(".dbf"):
        raise FileNotFoundError("A megadott DBF fájl nem található a NAS könyvtárban.")
    return target
