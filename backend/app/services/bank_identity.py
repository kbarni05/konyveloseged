"""Bankkivonat alapján történő ügyfél-azonosítás.

A kivonat fejlécéből kiolvassuk a számlatulajdonost, a számlaszámot/IBAN-t és az
időszakot. Az azonosítás elsődleges kulcsa a számlaszám (normalizálva, csak
számjegyek), másodlagos a név (normalizálva: ékezet, forma, KFT./Kft.).
"""
from __future__ import annotations

import re
import unicodedata
from typing import Optional

# A banki PDF-ek beágyazott betűkészlete elrontja az ékezeteket; a párokat előbb
# cseréljük, mert van olyan betű, ami két karakterből áll (AD -> í).
_PAIRS = (("AD", "í"), ("AD", "í"))
_SINGLE = str.maketrans(
    {
        "©": "é",
        "½": "é",
        "ë": "ó",
        "£": "á",
        "¶": "Á",
        "¨": "ö",
        "¼": "ü",
        "µ": "ű",
        "ì": "ő",
        "ñ": "ú",
        "¤": "Ó",
    }
)


def repair(text: str) -> str:
    """A tipikus PDF-ékezethibák visszaállítása."""
    for pair in _PAIRS:
        text = text.replace(pair[0], pair[1])
    return text.translate(_SINGLE)


def normalize_account(value: Optional[str]) -> Optional[str]:
    """Számlaszám/IBAN normalizálása: csak a számjegyek maradnak."""
    if not value:
        return None
    digits = re.sub(r"\D", "", value)
    if len(digits) < 8:
        return None
    # IBAN esetén az országkód és az ellenőrző számjegyek levágása.
    if len(digits) >= 24:
        digits = digits[-24:]
    return digits


def normalize_name(value: Optional[str]) -> str:
    if not value:
        return ""
    text = unicodedata.normalize("NFKD", value.lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"\b(kft|kht|bt|zrt|nyrt|korlatolt felelossegu tarsasag)\b\.?", "", text)
    return re.sub(r"[^a-z0-9]+", "", text)


def extract_identity(text: str) -> dict:
    """Fejléc-adatok kinyerése egy bankkivonat szövegéből."""
    fixed = repair(text)

    owner = None
    m = re.search(
        r"Sz[a-z\w]*mlatulajdonos\s*:?\s*(.{3,120}?)"
        r"(?=\s*(?:Sz[a-z\w]*mlat|P[a-z\w]*nzforgalmi|Sz[a-z\w]*mla azonos|T[a-z\w]*rgyid|Kivonat|$))",
        fixed,
        re.IGNORECASE,
    )
    if m:
        owner = m.group(1).strip(" .;")

    account = None
    m = re.search(
        r"jelz[^\n:]{0,20}sz[a-z\w]*m\s*:?\s*([\d][\d\s\-]{7,40})", fixed, re.IGNORECASE
    )
    if m:
        account = normalize_account(m.group(1))

    iban = None
    m = re.search(r"IBAN\s*:?\s*([A-Z]{2}\d{2}(?:\s*\d{4}){3,7})", fixed)
    if m:
        iban = normalize_account(m.group(1))

    period = period_from = period_to = None
    m = re.search(
        r"T[a-z\w]*rgyid[^\n]{0,20}szak\s*:?\s*(\d{4})\.\s*(\d{2})\.\s*(\d{2})\.?\s*[-–]\s*(\d{4})\.\s*(\d{2})\.\s*(\d{2})",
        fixed,
    )
    if m:
        period = f"{m.group(1)}-{m.group(2)}"
        period_from = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
        period_to = f"{m.group(4)}-{m.group(5)}-{m.group(6)}"

    return {
        "owner_name": owner,
        "account": account or iban,
        "iban": iban,
        "period": period,
        "period_from": period_from,
        "period_to": period_to,
    }


def find_client(db, account: Optional[str], owner_name: Optional[str]):
    """Meglévő ügyfél keresése számlaszám, majd név alapján."""
    from app.models import Client

    if account:
        hit = db.query(Client).filter(Client.bank_account == account).first()
        if hit is not None:
            return hit, "account"

    wanted = normalize_name(owner_name)
    if wanted:
        candidates = db.query(Client).all()
        exact = [c for c in candidates if normalize_name(c.name) == wanted]
        if len(exact) == 1:
            return exact[0], "name"
        partial = [c for c in candidates if wanted and wanted in normalize_name(c.name)]
        if len(partial) == 1:
            return partial[0], "name_partial"

    return None, "none"
