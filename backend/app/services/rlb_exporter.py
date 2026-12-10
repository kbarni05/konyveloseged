import csv
import io
import os
import re
import struct
import zipfile
from datetime import date
from decimal import Decimal
from typing import Iterable, Sequence

from app.models import Invoice

# RLB fizetési mód kódok: 1=Készpénz, 2=Átutalás, 3=Utánvét, 5=Bankkártya
RLB_PAYMENT_METHOD_MAP = {
    "CASH": 1,
    "TRANSFER": 2,
    "COD": 3,
    "CARD": 5,
    "VOUCHER": 1,
    "OTHER": 2,
}

# RLB ÁFA kulcs / kód megfeleltetés
RLB_VAT_CODE_MAP = {
    "27": "27",
    "18": "18",
    "5": "5",
    "0": "0",
    "AAM": "AAM",
    "TAM": "TAM",
    "FAD": "FAD",
    "KBAET": "EU",
    "EAM": "EAM",
}


def map_payment_method(method: str) -> int:
    return RLB_PAYMENT_METHOD_MAP.get((method or "TRANSFER").upper(), 2)


def map_vat_code(vat_rate: str) -> str:
    key = (vat_rate or "27").upper().strip()
    return RLB_VAT_CODE_MAP.get(key, key[:6])


def _to_huf(amount: Decimal, currency: str, exchange_rate: Decimal) -> Decimal:
    if (currency or "HUF").upper() == "HUF":
        return amount
    rate = exchange_rate if exchange_rate and exchange_rate > 0 else Decimal("1")
    return (amount * rate).quantize(Decimal("0.01"))


def _encode_cp1250(text: str, length: int) -> bytes:
    raw = (text or "").encode("cp1250", errors="replace")[:length]
    return raw.ljust(length, b" ")


def _format_dbf_date(d: date | None) -> bytes:
    if not d:
        return b"        "
    return d.strftime("%Y%m%d").encode("ascii")


def _format_dbf_number(value: Decimal | int | float, length: int, decimals: int) -> bytes:
    fmt = f"{{:>{length}.{decimals}f}}" if decimals > 0 else f"{{:>{length}d}}"
    val = int(round(value)) if decimals == 0 else float(value)
    s = fmt.format(val)
    if len(s) > length:
        s = s[-length:]
    return s.encode("ascii")


def _write_dbf(fields: Sequence[tuple[str, str, int, int]], records: Sequence[dict]) -> bytes:
    """
    dBase III+ (.DBF) bináris fájl generálása Windows-1250 (0xC8) kódlappal az RLB-60 programhoz.
    fields: [(NAME, TYPE ('C'|'N'|'D'), LENGTH, DECIMALS), ...]
    """
    num_records = len(records)
    num_fields = len(fields)
    header_len = 32 + num_fields * 32 + 1
    record_len = 1 + sum(f[2] for f in fields)

    today = date.today()
    buf = io.BytesIO()

    # 32-byte DBF Header (byte 29 = 0xC8 -> Windows-1250 Eastern European)
    header = struct.pack(
        "<BBBBIHH17xB2x",
        0x03,  # dBase III+ without memo
        today.year - 1900,
        today.month,
        today.day,
        num_records,
        header_len,
        record_len,
        0xC8,  # cp1250 language driver ID
    )
    buf.write(header)

    # 32-byte Field Descriptors
    for name, ftype, length, decimals in fields:
        name_bytes = name.upper().encode("ascii")[:11].ljust(11, b"\x00")
        ftype_byte = ftype.encode("ascii")[:1]
        desc = struct.pack("<11sc4xBB14x", name_bytes, ftype_byte, length, decimals)
        buf.write(desc)

    buf.write(b"\x0D")  # Header terminator

    # Records
    for rec in records:
        buf.write(b" ")  # Not deleted
        for name, ftype, length, decimals in fields:
            val = rec.get(name)
            if ftype == "C":
                buf.write(_encode_cp1250(str(val or ""), length))
            elif ftype == "D":
                buf.write(_format_dbf_date(val))
            elif ftype == "N":
                buf.write(_format_dbf_number(val if val is not None else 0, length, decimals))
            else:
                buf.write(b" " * length)

    buf.write(b"\x1A")  # EOF marker
    return buf.getvalue()


KETTOS_FIELDS = [
    ("SZLASZAM", "C", 25, 0),
    ("IRANY", "C", 1, 0),  # V = Vevő (kimenő), S = Szállító (bejövő)
    ("KELT", "D", 8, 0),
    ("TELJ", "D", 8, 0),
    ("FIZHAT", "D", 8, 0),
    ("NEV", "C", 60, 0),
    ("ADOSZAM", "C", 15, 0),
    ("KADOSZAM", "C", 15, 0),
    ("OKD", "C", 2, 0),
    ("IRSZ", "C", 10, 0),
    ("VAROS", "C", 30, 0),
    ("UTCA", "C", 50, 0),
    ("NETTO", "N", 14, 2),
    ("AFA", "N", 14, 2),
    ("BRUTTO", "N", 14, 2),
    ("DEVIZA", "C", 3, 0),
    ("DEV_BRUTTO", "N", 14, 2),
    ("ARFOLYAM", "N", 10, 4),
    ("FIZMOD", "N", 1, 0),
    ("AFAKOD", "C", 6, 0),
    ("MEGJEGYZ", "C", 50, 0),
]

EGYSZERES_FIELDS = [
    ("SZLASZAM", "C", 25, 0),
    ("IRANY", "C", 1, 0),
    ("KELT", "D", 8, 0),
    ("TELJ", "D", 8, 0),
    ("FIZHAT", "D", 8, 0),
    ("NEV", "C", 60, 0),
    ("ADOSZAM", "C", 15, 0),
    ("NETTO", "N", 14, 2),
    ("AFA", "N", 14, 2),
    ("BRUTTO", "N", 14, 2),
    ("FIZMOD", "N", 1, 0),
    ("AFAKOD", "C", 6, 0),
    ("MEGJEGYZ", "C", 50, 0),
]


def _invoice_to_rlb_record(inv: Invoice) -> dict:
    net_huf = _to_huf(inv.net_amount, inv.currency, inv.exchange_rate)
    vat_huf = _to_huf(inv.vat_amount, inv.currency, inv.exchange_rate)
    gross_huf = _to_huf(inv.gross_amount, inv.currency, inv.exchange_rate)
    return {
        "SZLASZAM": inv.invoice_number,
        "IRANY": "V" if inv.direction == "OUTBOUND" else "S",
        "KELT": inv.issue_date,
        "TELJ": inv.delivery_date or inv.issue_date,
        "FIZHAT": inv.payment_due_date or inv.issue_date,
        "NEV": inv.partner_name,
        "ADOSZAM": inv.partner_tax_number or "",
        "KADOSZAM": inv.partner_eu_vat or "",
        "OKD": (inv.partner_country or "HU")[:2].upper(),
        "IRSZ": inv.partner_zip or "",
        "VAROS": inv.partner_city or "",
        "UTCA": inv.partner_address or "",
        "NETTO": net_huf,
        "AFA": vat_huf,
        "BRUTTO": gross_huf,
        "DEVIZA": (inv.currency or "HUF")[:3].upper(),
        "DEV_BRUTTO": inv.gross_amount,
        "ARFOLYAM": inv.exchange_rate or Decimal("1.0000"),
        "FIZMOD": map_payment_method(inv.payment_method),
        "AFAKOD": map_vat_code(inv.vat_rate),
        "MEGJEGYZ": inv.notes or (inv.nav_transaction_id or ""),
    }


def export_rlb_dbf_kettos(invoices: Iterable[Invoice]) -> bytes:
    """Kettős könyvvitel: KSZLAKET.DBF"""
    records = [_invoice_to_rlb_record(inv) for inv in invoices]
    return _write_dbf(KETTOS_FIELDS, records)


def export_rlb_dbf_egyszeres(invoices: Iterable[Invoice]) -> bytes:
    """Egyszeres könyvvitel / Pénztárkönyv: KSZAMLAK.DBF"""
    records = [_invoice_to_rlb_record(inv) for inv in invoices]
    return _write_dbf(EGYSZERES_FIELDS, records)


CSV_COLUMNS = [
    "SZLASZAM",
    "IRANY",
    "KELT",
    "TELJ",
    "FIZHAT",
    "NEV",
    "ADOSZAM",
    "KADOSZAM",
    "OKD",
    "IRSZ",
    "VAROS",
    "UTCA",
    "NETTO_FT",
    "AFA_FT",
    "BRUTTO_FT",
    "DEVIZA",
    "DEV_BRUTTO",
    "ARFOLYAM",
    "FIZMOD",
    "AFAKOD",
    "MEGJEGYZ",
]


def _fmt_rlb_csv_date(d: date | None) -> str:
    return d.strftime("%Y.%m.%d") if d else ""


def export_rlb_csv(invoices: Iterable[Invoice], encoding: str = "cp1250") -> bytes:
    """RLB CSV IMPORT formátum (pontosvesszővel elválasztva, YYYY.MM.DD dátumokkal)."""
    text_io = io.StringIO()
    writer = csv.writer(text_io, delimiter=";", lineterminator="\r\n")
    writer.writerow(CSV_COLUMNS)

    for inv in invoices:
        rec = _invoice_to_rlb_record(inv)
        writer.writerow(
            [
                rec["SZLASZAM"],
                rec["IRANY"],
                _fmt_rlb_csv_date(rec["KELT"]),
                _fmt_rlb_csv_date(rec["TELJ"]),
                _fmt_rlb_csv_date(rec["FIZHAT"]),
                rec["NEV"],
                rec["ADOSZAM"],
                rec["KADOSZAM"],
                rec["OKD"],
                rec["IRSZ"],
                rec["VAROS"],
                rec["UTCA"],
                f"{rec['NETTO']:.2f}",
                f"{rec['AFA']:.2f}",
                f"{rec['BRUTTO']:.2f}",
                rec["DEVIZA"],
                f"{rec['DEV_BRUTTO']:.2f}",
                f"{rec['ARFOLYAM']:.4f}",
                rec["FIZMOD"],
                rec["AFAKOD"],
                rec["MEGJEGYZ"],
            ]
        )

    return text_io.getvalue().encode(encoding, errors="replace")


def _safe_filename(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_") or "bizonylat"


def export_rlb_zip_bundle(
    invoices: list[Invoice],
    bookkeeping_type: str,
    upload_dir: str,
    csv_encoding: str = "cp1250",
) -> bytes:
    """Teljes RLB csomag: DBF + CSV + párosított számlaképek mappába rendezve."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        if bookkeeping_type == "egyszeres":
            zf.writestr("KSZAMLAK.DBF", export_rlb_dbf_egyszeres(invoices))
        else:
            zf.writestr("KSZLAKET.DBF", export_rlb_dbf_kettos(invoices))

        zf.writestr("rlb_import.csv", export_rlb_csv(invoices, encoding=csv_encoding))

        for inv in invoices:
            if inv.document and inv.document.stored_filename:
                full_path = os.path.join(upload_dir, inv.document.stored_filename)
                if os.path.isfile(full_path):
                    _, ext = os.path.splitext(inv.document.original_filename)
                    arc_name = f"szamlakepek/{_safe_filename(inv.invoice_number)}{ext or '.pdf'}"
                    zf.write(full_path, arcname=arc_name)

    return buf.getvalue()
