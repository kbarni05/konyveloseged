import csv
import io
import uuid
import os
import re
import struct
import zipfile
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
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


def _round_huf(value: Decimal) -> Decimal:
    """A DBF N12 mező egész forintot tárol, ezért kerekítünk."""
    return Decimal(value).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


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


def _write_dbf(
    fields: Sequence[tuple[str, str, int, int]],
    records: Sequence[dict],
    vfp_dbc: str | None = None,
) -> bytes:
    """
    dBase III+ (.DBF) bináris fájl generálása Windows-1250 (0xC8) kódlappal az RLB-60 programhoz.
    fields: [(NAME, TYPE ('C'|'N'|'D'), LENGTH, DECIMALS), ...]
    """
    num_records = len(records)
    num_fields = len(fields)
    # A valódi RLB-fájlok Visual FoxPro 0x30-as változatúak, és a fejléc után
    # 263 bájtos „backlink” áll a hozzájuk tartozó adatbázis-konténer nevével
    # (pl. "kettos.dbc"). Enélkül a fájl ugyan olvasható, de nem azonos
    # szerkezetű azzal, amit az RLB-60 maga ír.
    version_byte = 0x30 if vfp_dbc is not None else 0x03
    backlink = b""
    if vfp_dbc is not None:
        backlink = vfp_dbc.encode("ascii")[:263].ljust(263, b"\x00")
    header_len = 32 + num_fields * 32 + 1 + len(backlink)
    record_len = 1 + sum(f[2] for f in fields)

    today = date.today()
    buf = io.BytesIO()

    # 32-byte DBF Header (byte 29 = 0xC8 -> Windows-1250 Eastern European)
    header = struct.pack(
        "<BBBBIHH17xB2x",
        version_byte,
        today.year - 1900,
        today.month,
        today.day,
        num_records,
        header_len,
        record_len,
        0xC8,  # cp1250 language driver ID
    )
    # A 28. bájt a VFP tábla-jelzőképe: 0x01 = strukturált CDX tartozik hozzá.
    # Szándékosan 0: az exportált fájlhoz nem adunk .CDX-et, így nem hivatkozunk
    # hiányzó indexre. (A valódi fájlokban 0x01 áll, mert ott van Vevoszal.CDX.)
    buf.write(header)

    # 32-byte Field Descriptors
    # A VFP a mezőn belüli eltolást is a leíróba írja (12-15. bájt); a valódi
    # fájlokban ez kitöltött, nélküle a tábla „idegen” szerkezetűnek látszik.
    displacement = 1  # a rekord 0. bájtja a törlésjelző
    for name, ftype, length, decimals in fields:
        name_bytes = name.upper().encode("ascii")[:11].ljust(11, b"\x00")
        ftype_byte = ftype.encode("ascii")[:1]
        # A VFP az I (integer) és T (datetime) mezőket binárisként jelöli (0x04).
        flags = 0x04 if ftype in ("I", "T") else 0x00
        desc = struct.pack("<11sc4xBB14x", name_bytes, ftype_byte, length, decimals)
        desc = desc[:12] + struct.pack("<I", displacement) + desc[16:]
        desc = desc[:18] + bytes([flags]) + desc[19:]
        displacement += length
        buf.write(desc)

    buf.write(b"\x0D")  # Header terminator
    if backlink:
        buf.write(backlink)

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
            elif ftype == "L":
                buf.write(b"T" if val else b"F")
            elif ftype in ("I", "+"):
                buf.write(struct.pack("<i", int(val or 0))[:length].ljust(length, b"\x00"))
            elif ftype in ("T", "@"):
                if val is None:
                    buf.write(b"\x00" * length)
                else:
                    julian = val.date().toordinal() - date(4713, 1, 1).toordinal() + 1
                    millis = (val.hour * 3600 + val.minute * 60 + val.second) * 1000
                    buf.write(struct.pack("<ii", julian, millis))
            else:
                buf.write(b" " * length)

    buf.write(b"\x1A")  # EOF marker
    return buf.getvalue()


KETTOS_FIELDS = [
    # A valódi RLB számlafájl (Vevoszal.DBF) szerkezete, az ``/api/rlb/inspect``
    # által beolvasott sémából: 51 mező, cp1250, ugyanilyen sorrendben és
    # hosszokkal. A korábbi találgatott KSZLAKET-elrendezés megszűnt, mert a
    # valódi fájlokban annak 21 mezőjéből 17 nem is létezik.
    ("SORSZAM", "C", 16, 0),
    ("STATUSZ", "C", 1, 0),
    ("VSZFSZ", "C", 8, 0),
    ("KELT", "D", 8, 0),
    ("TELJ", "D", 8, 0),
    ("AFAESED", "D", 8, 0),
    ("FIZHAT", "D", 8, 0),
    ("FIZMOD", "N", 1, 0),
    ("MSZ", "C", 10, 0),
    ("BIZSZAM", "C", 50, 0),
    ("PARTKOD", "N", 7, 0),
    ("PARTNEV", "C", 60, 0),
    ("MEGJEGYZES", "C", 40, 0),
    ("NETTOSSZ", "N", 12, 0),
    ("AFAOSSZ", "N", 12, 0),
    ("BRUTTOSSZ", "N", 12, 0),
    ("REND", "L", 1, 0),
    ("RENDEZVE", "N", 12, 0),
    ("UTRENDDAT", "D", 8, 0),
    ("RSORSZAM", "C", 16, 0),
    ("CSAKPU", "L", 1, 0),
    ("EIDOSZAK", "L", 1, 0),
    ("DEVIZA", "L", 1, 0),
    ("PUAFA", "L", 1, 0),
    ("ARFOLYAM", "N", 12, 4),
    ("ERTEK", "N", 12, 2),
    ("DEVNEM", "C", 3, 0),
    ("DEVREND", "N", 12, 2),
    ("AKTREND", "N", 12, 0),
    ("DEVAKTREND", "N", 12, 2),
    ("ELTEROAFA", "L", 1, 0),
    ("KIVALASZT", "L", 1, 0),
    ("GUID", "C", 32, 0),
    ("TETAFA", "L", 1, 0),
    ("KORREKCIO", "L", 1, 0),
    ("EBIZSZAM", "C", 50, 0),
    ("EKELTE", "D", 8, 0),
    ("ETELJ", "D", 8, 0),
    ("ENETTO", "N", 12, 0),
    ("EAFA", "N", 12, 0),
    ("TAFAELTER", "L", 1, 0),
    ("TAFAOSSZ", "N", 12, 0),
    ("TALAP", "N", 12, 0),
    ("TELJTET", "D", 8, 0),
    ("CBID", "I", 4, 0),
    ("KONYVDAT", "T", 8, 0),
    ("SZOVEG", "C", 254, 0),
    ("VEGSZAMLA", "L", 1, 0),
    ("VEGSZNETTO", "N", 12, 0),
    ("VEGSZAFA", "N", 12, 0),
    ("IELHAT", "L", 1, 0),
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
    """Egy számla leképezése a Vevoszal.DBF mezőire.

    Az ismert jelentésű mezőket töltjük; a könyvelés-technikai mezők (főkönyvi
    szám, rendezés, kiválasztás) semleges értéket kapnak, mert azokat a
    könyvelőprogram tölti ki a könyvelés során.
    """
    # Az adatbázis összegei FORINTBAN vannak (az import már átszámolta), ezért
    # itt nem szorzunk átváltási árfolyammal — különben kétszeres átváltás lenne.
    net_huf = _round_huf(inv.net_amount or 0)
    vat_huf = _round_huf(inv.vat_amount or 0)
    gross_huf = _round_huf(inv.gross_amount or 0)
    currency = (inv.currency or "HUF").upper()[:3]
    is_foreign = currency not in ("HUF", "")
    rate = inv.exchange_rate or Decimal("1")
    if is_foreign and rate:
        # Az ERTEK/DEVREND a deviza-összeg, a NETTOSSZ/BRUTTOSSZ marad forintban.
        dev_gross = (Decimal(inv.gross_amount or 0) / Decimal(rate)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        arfolyam = Decimal(rate)
    else:
        dev_gross = Decimal("0.00")
        arfolyam = Decimal("0.0000")
    return {
        "SORSZAM": (inv.invoice_number or "")[:16],
        "STATUSZ": "V" if inv.direction == "OUTBOUND" else "S",
        "VSZFSZ": "",
        "KELT": inv.issue_date,
        "TELJ": inv.delivery_date or inv.issue_date,
        # A valódi fájlokban az áfa esedékessége a teljesítés napja (635/637 sor).
        "AFAESED": inv.delivery_date or inv.issue_date,
        "FIZHAT": inv.payment_due_date or inv.issue_date,
        "FIZMOD": map_payment_method(inv.payment_method),
        "MSZ": "",
        "BIZSZAM": (inv.invoice_number or "")[:50],
        "PARTKOD": 0,
        "PARTNEV": (inv.partner_name or "")[:60],
        "MEGJEGYZES": (inv.notes or "")[:40],
        "NETTOSSZ": net_huf,
        "AFAOSSZ": vat_huf,
        "BRUTTOSSZ": gross_huf,
        "REND": False,
        "RENDEZVE": 0,
        "UTRENDDAT": None,
        "RSORSZAM": "",
        "CSAKPU": False,
        "EIDOSZAK": False,
        "DEVIZA": is_foreign,
        "PUAFA": False,
        "ARFOLYAM": arfolyam,
        "ERTEK": dev_gross,
        "DEVNEM": currency if is_foreign else "",
        "DEVREND": dev_gross,
        "AKTREND": 0,
        "DEVAKTREND": 0,
        "ELTEROAFA": False,
        "KIVALASZT": False,
        "GUID": uuid.uuid4().hex,
        "TETAFA": False,
        "KORREKCIO": False,
        "EBIZSZAM": "",
        "EKELTE": None,
        "ETELJ": None,
        "ENETTO": 0,
        "EAFA": 0,
        "TAFAELTER": False,
        "TAFAOSSZ": 0,
        "TALAP": 0,
        "TELJTET": None,
        "CBID": 0,
        "KONYVDAT": None,
        "SZOVEG": (inv.partner_name or "")[:254],
        "VEGSZAMLA": False,
        "VEGSZNETTO": 0,
        "VEGSZAFA": 0,
        "IELHAT": False,
    }


def export_rlb_dbf_kettos(invoices: Iterable[Invoice]) -> bytes:
    """Kettős könyvvitel: Vevoszal.DBF, a valódi RLB-fájl szerkezetével.

    A valódi fájlok Visual FoxPro 0x30-as változatúak, és a `kettos.dbc`
    adatbázis-konténerhez kötöttek — ezt a fejléc backlink mezője hordozza.
    """
    records = [_invoice_to_rlb_record(inv) for inv in invoices]
    return _write_dbf(KETTOS_FIELDS, records, vfp_dbc="kettos.dbc")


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


def _invoice_to_csv_record(inv: Invoice) -> dict:
    """Az RLB CSV-import saját (nem DBF) oszlopkészlete.

    Ez a formátum a saját importőrünk kísérő formátuma, ezért itt a CSV-fejléc
    mezőneveit használjuk, nem a Vevoszal.DBF oszlopait.
    """
    return {
        "SZLASZAM": (inv.invoice_number or "")[:64],
        "IRANY": "K" if inv.direction == "OUTBOUND" else "B",
        "KELT": inv.issue_date,
        "TELJ": inv.delivery_date or inv.issue_date,
        "FIZHAT": inv.payment_due_date or inv.issue_date,
        "NEV": (inv.partner_name or "")[:120],
        "ADOSZAM": (inv.partner_tax_number or "")[:32],
        "KADOSZAM": (inv.partner_eu_vat or "")[:32],
        "OKD": "",
        "IRSZ": (inv.partner_zip or "")[:16],
        "VAROS": (inv.partner_city or "")[:64],
        "UTCA": (inv.partner_address or "")[:120],
        "NETTO": inv.net_amount,
        "AFA": inv.vat_amount,
        "BRUTTO": inv.gross_amount,
        "DEVIZA": (inv.currency or "HUF").upper()[:3],
        "DEV_BRUTTO": inv.gross_amount,
        "ARFOLYAM": inv.exchange_rate or Decimal("1"),
        "FIZMOD": map_payment_method(inv.payment_method),
        "AFAKOD": inv.vat_rate or "",
        "MEGJEGYZ": (inv.notes or "")[:40],
    }


def export_rlb_csv(invoices: Iterable[Invoice], encoding: str = "cp1250") -> bytes:
    """RLB CSV IMPORT formátum (pontosvesszővel elválasztva, YYYY.MM.DD dátumokkal)."""
    text_io = io.StringIO()
    writer = csv.writer(text_io, delimiter=";", lineterminator="\r\n")
    writer.writerow(CSV_COLUMNS)

    for inv in invoices:
        rec = _invoice_to_csv_record(inv)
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
            zf.writestr("Vevoszal.DBF", export_rlb_dbf_kettos(invoices))

        zf.writestr("rlb_import.csv", export_rlb_csv(invoices, encoding=csv_encoding))

        for inv in invoices:
            if inv.document and inv.document.stored_filename:
                full_path = os.path.join(upload_dir, inv.document.stored_filename)
                if os.path.isfile(full_path):
                    _, ext = os.path.splitext(inv.document.original_filename)
                    arc_name = f"szamlakepek/{_safe_filename(inv.invoice_number)}{ext or '.pdf'}"
                    zf.write(full_path, arcname=arc_name)

    return buf.getvalue()
