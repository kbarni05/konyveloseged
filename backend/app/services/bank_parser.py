import csv
import io
import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from pypdf import PdfReader


@dataclass
class BankTransaction:
    booking_date: str
    partner: str
    description: str
    amount: Decimal
    currency: str
    direction: str  # T (terhelés / kiadás) | J (jóváírás / bevétel)


def _clean_amount(val: str) -> Decimal:
    s = (val or "").strip().replace("\u00a0", "").replace(" ", "")
    if not s:
        return Decimal("0.00")
    # Handle Hungarian/EU format like 12.345,67 vs US 12,345.67
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    s = re.sub(r"[^0-9.+-]", "", s)
    try:
        return Decimal(s)
    except InvalidOperation:
        return Decimal("0.00")


def _normalize_date(val: str) -> str:
    s = (val or "").strip()
    if not s:
        return ""
    s_clean = s[:10].replace(".", "-").replace("/", "-")
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%m-%d-%Y"):
        try:
            return datetime.strptime(s_clean, fmt).strftime("%Y.%m.%d")
        except ValueError:
            continue
    return s[:10]


def _pick_col(row: dict[str, str], *candidates: str) -> str:
    lower_map = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
    for cand in candidates:
        for k, v in lower_map.items():
            if cand in k and v:
                return v
    return ""


def parse_bank_csv(data: bytes, bank_hint: str = "") -> dict[str, Any]:
    """
    OTP, Wise, Revolut, K&H, Erste és általános banki CSV kivonatok feldolgozása.
    """
    text = None
    for enc in ("utf-8-sig", "cp1250", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = data.decode("utf-8", errors="replace")

    sample = text[:2048]
    delimiter = ";" if sample.count(";") >= sample.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)

    detected_bank = bank_hint or "Általános CSV"
    headers_lower = " ".join((h or "").lower() for h in (reader.fieldnames or []))
    if "transferwise" in headers_lower or "payer name" in headers_lower or "payee name" in headers_lower:
        detected_bank = "Wise"
    elif "started date" in headers_lower and "completed date" in headers_lower:
        detected_bank = "Revolut"
    elif "könyvelés dátuma" in headers_lower or "tranzakció dátuma" in headers_lower:
        detected_bank = bank_hint or "Magyar bank (OTP/K&H/Erste)"

    txs: list[BankTransaction] = []
    total_credit = Decimal("0.00")
    total_debit = Decimal("0.00")

    for row in reader:
        dt = _normalize_date(
            _pick_col(
                row,
                "completed date",
                "started date",
                "könyvelés",
                "dátum",
                "datum",
                "date",
                "értéknap",
            )
        )
        amount_str = _pick_col(row, "amount", "összeg", "osszeg", "tranzakció összege")
        if not amount_str:
            credit_str = _pick_col(row, "jóváírás", "jovairas", "credit")
            debit_str = _pick_col(row, "terhelés", "terheles", "debit")
            if credit_str:
                amt = abs(_clean_amount(credit_str))
            elif debit_str:
                amt = -abs(_clean_amount(debit_str))
            else:
                continue
        else:
            amt = _clean_amount(amount_str)

        if not dt and amt == 0:
            continue

        partner = _pick_col(
            row,
            "partner",
            "ellenoldali",
            "payee name",
            "payer name",
            "merchant",
            "név",
            "nev",
        ) or "Banki tétel"
        desc = _pick_col(
            row,
            "közlemény",
            "kozlemeny",
            "description",
            "reference",
            "megjegyzés",
            "note",
        )
        currency = (_pick_col(row, "currency", "deviza", "pénznem", "penznem") or "HUF")[:3].upper()
        direction = "J" if amt >= 0 else "T"
        if amt >= 0:
            total_credit += amt
        else:
            total_debit += abs(amt)

        txs.append(
            BankTransaction(
                booking_date=dt,
                partner=partner[:80],
                description=desc[:140],
                amount=amt,
                currency=currency,
                direction=direction,
            )
        )

    return {
        "detected_bank": detected_bank,
        "format": "CSV",
        "transaction_count": len(txs),
        "total_credit": str(total_credit.quantize(Decimal("0.01"))),
        "total_debit": str(total_debit.quantize(Decimal("0.01"))),
        "net_change": str((total_credit - total_debit).quantize(Decimal("0.01"))),
        "transactions": [
            {
                "booking_date": t.booking_date,
                "partner": t.partner,
                "description": t.description,
                "amount": f"{t.amount:.2f}",
                "currency": t.currency,
                "direction": t.direction,
            }
            for t in txs
        ],
    }


PDF_LINE_RE = re.compile(
    r"(\d{4}[.\-/]\d{2}[.\-/]\d{2})\s+(.+?)\s+([+-]?\d[\d\s.]*(?:[.,]\d{2})?)\s*(HUF|EUR|USD|GBP|Ft)?$"
)



# Az OTP PDF-jei beágyazott betűkészlettel készülnek, ezért a szövegkinyerés
# elrontja az ékezetes betűket (K£rtyatranzakcië -> Kártyatranzakció). A számok
# és a dátumok viszont helyesek, ezért a tételeket ezek alapján bontjuk ki.
_OTP_MOJIBAKE = str.maketrans({"©": "é", "½": "é", "ë": "ó", "£": "á", "¶": "Á", "¨": "ö", "¼": "ü", "µ": "ű"})


def _parse_pdf_blob(text: str) -> list[tuple[str, str, Decimal]]:
    """Tételek kinyerése folyó szövegű PDF-ből (OTP-stílus).

    A kivonat szövege egyetlen folyamban jön, ezben a sor-alapú minta nem
    talál semmit. A dátumok viszont tagolják: minden tételnél a könyvelési dátum
    után jön a leírás, majd az előjeles összeg.
    """
    rows: list[tuple[str, str, Decimal]] = []
    parts = re.split(r"(\d{4}\.\d{2}\.\d{2}\.)", text)
    for i in range(1, len(parts) - 1, 2):
        date_raw, body = parts[i], parts[i + 1].strip()
        # Az értéknapos blokk a "Referencia:"-szal kezdődik és ugyanazt az
        # összeget ismétli — azt kihagyjuk, különben duplán számolnánk.
        if body.startswith("Referencia:"):
            continue
        m = re.search(r"([+-]?\s*\d[\d\s.]*,\d{2})\s*$", body)
        if not m:
            continue
        amount = _clean_amount(m.group(1))
        desc = body[: m.start()].strip().translate(_OTP_MOJIBAKE)
        if not desc:
            continue
        rows.append((_normalize_date(date_raw), desc, amount))
    return rows


def parse_bank_pdf(data: bytes, bank_hint: str = "") -> dict[str, Any]:
    """PDF bankkivonat szöveg alapú tétel-kinyerése (OTP, Wise, Revolut, stb.)."""
    reader = PdfReader(io.BytesIO(data))
    full_text = "\n".join((p.extract_text() or "") for p in reader.pages)
    scanned = len(full_text.strip()) < 100

    detected_bank = bank_hint or "PDF Bankkivonat"
    low = full_text.lower()
    if "revolut" in low:
        detected_bank = "Revolut (PDF)"
    elif "wise" in low or "transferwise" in low:
        detected_bank = "Wise (PDF)"
    elif "otp bank" in low or "otpbank" in low:
        detected_bank = "OTP Bank (PDF)"
    elif "k&h" in low:
        detected_bank = "K&H Bank (PDF)"
    elif "raiffeisen" in low:
        detected_bank = "Raiffeisen (PDF)"
    elif "erste" in low:
        detected_bank = "Erste Bank (PDF)"

    txs: list[BankTransaction] = []
    total_credit = Decimal("0.00")
    total_debit = Decimal("0.00")

    for line in full_text.splitlines():
        m = PDF_LINE_RE.search(line.strip())
        if not m:
            continue
        dt = _normalize_date(m.group(1))
        desc = m.group(2).strip()
        amt = _clean_amount(m.group(3))
        curr = (m.group(4) or "HUF").upper()
        if curr == "FT":
            curr = "HUF"
        direction = "J" if amt >= 0 else "T"
        if amt >= 0:
            total_credit += amt
        else:
            total_debit += abs(amt)
        txs.append(
            BankTransaction(
                booking_date=dt,
                partner=desc[:60],
                description=desc[:140],
                amount=amt,
                currency=curr,
                direction=direction,
            )
        )

    if not txs:
        # Folyó szövegű (OTP-szerű) kivonat: a dátum/összeg párokból bontjuk ki.
        for dt, desc, amt in _parse_pdf_blob(full_text):
            if amt >= 0:
                total_credit += amt
            else:
                total_debit += abs(amt)
            txs.append(
                BankTransaction(
                    booking_date=dt,
                    partner=desc[:60],
                    description=desc[:140],
                    amount=amt,
                    currency="HUF",
                    direction="J" if amt >= 0 else "T",
                )
            )

    warning = None
    if scanned:
        warning = (
            "A PDF nem tartalmaz szövegréteget (beszkennelt kivonat), ezért a tételek "
            "nem olvashatók ki. OCR szükséges, vagy tölts fel szöveges PDF-et."
        )
    elif not txs:
        warning = "A PDF-ben nem találtam felismerhető tételt — ellenőrizd, hogy bankkivonat-e."

    return {
        "detected_bank": detected_bank,
        "format": "PDF",
        "warning": warning,
        "scanned": scanned,
        "transaction_count": len(txs),
        "total_credit": str(total_credit.quantize(Decimal("0.01"))),
        "total_debit": str(total_debit.quantize(Decimal("0.01"))),
        "net_change": str((total_credit - total_debit).quantize(Decimal("0.01"))),
        "transactions": [
            {
                "booking_date": t.booking_date,
                "partner": t.partner,
                "description": t.description,
                "amount": f"{t.amount:.2f}",
                "currency": t.currency,
                "direction": t.direction,
            }
            for t in txs
        ],
    }


def parse_bank_statement(data: bytes, filename: str, bank_hint: str = "") -> dict[str, Any]:
    if filename.lower().endswith(".pdf"):
        return parse_bank_pdf(data, bank_hint=bank_hint)
    return parse_bank_csv(data, bank_hint=bank_hint)


def transactions_to_rlb_bank_csv(transactions: list[dict[str, Any]], encoding: str = "cp1250") -> bytes:
    """RLB-kompatibilis banki CSV export (pontosvesszővel elválasztva)."""
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    writer.writerow(["DATUM", "IRANY", "PARTNER", "KOZLEMENY", "OSSZEG", "DEVIZA"])
    for tx in transactions:
        writer.writerow(
            [
                tx.get("booking_date", ""),
                tx.get("direction", "T"),
                tx.get("partner", ""),
                tx.get("description", ""),
                tx.get("amount", "0.00"),
                tx.get("currency", "HUF"),
            ]
        )
    return buf.getvalue().encode(encoding, errors="replace")
