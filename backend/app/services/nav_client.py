import base64
import gzip
import hashlib
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional

import os

import httpx
from cryptography.hazmat.primitives import padding as sym_padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from lxml import etree

from app.config import settings

NAV_API_NS = "http://schemas.nav.gov.hu/OSA/3.0/api"
NAV_COMMON_NS = "http://schemas.nav.gov.hu/NTCA/1.0/common"
NAV_DATA_NS = "http://schemas.nav.gov.hu/OSA/3.0/data"
NAV_BASE_NS = "http://schemas.nav.gov.hu/OSA/3.0/base"

NAV_ENDPOINTS = {
    "demo": "https://api-test.onlineszamla.nav.gov.hu/invoiceService/v3",
    "test": "https://api-test.onlineszamla.nav.gov.hu/invoiceService/v3",
    "prod": "https://api.onlineszamla.nav.gov.hu/invoiceService/v3",
}

# Éles NAV hívás csak akkor indul, ha a környezet ezt kifejezetten engedi.
_LIVE_FLAG = ("1", "true", "igen", "yes")


class NavApiError(Exception):
    """NAV Online Számla 3.0 API hiba."""


@dataclass
class ParsedNavInvoice:
    direction: str
    invoice_number: str
    issue_date: date
    delivery_date: Optional[date]
    payment_due_date: Optional[date]
    partner_name: str
    partner_tax_number: Optional[str]
    partner_eu_vat: Optional[str]
    partner_country: str
    partner_zip: Optional[str]
    partner_city: Optional[str]
    partner_address: Optional[str]
    net_amount: Decimal
    vat_amount: Decimal
    gross_amount: Decimal
    currency: str
    exchange_rate: Decimal
    vat_rate: str
    payment_method: str
    nav_transaction_id: Optional[str]
    raw_xml: str
    source: str = "nav_api"


def clean_tax_number_core(tax_number: str) -> str:
    digits = "".join(ch for ch in (tax_number or "") if ch.isdigit())
    return digits[:8]


def build_password_hash(password: str) -> str:
    return hashlib.sha512(password.encode("utf-8")).hexdigest().upper()


def build_request_signature(request_id: str, timestamp_utc: datetime, signature_key: str) -> str:
    """
    NAV 3.0 requestSignature = UPPER(SHA3-512(requestId + YYYYMMDDhhmmss(UTC) + signatureKey))
    """
    ts_mask = timestamp_utc.astimezone(timezone.utc).strftime("%Y%m%d%H%M%S")
    raw = f"{request_id}{ts_mask}{signature_key}".encode("utf-8")
    return hashlib.sha3_512(raw).hexdigest().upper()


def _format_nav_timestamp(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _new_request_id() -> str:
    return f"KS{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}{uuid.uuid4().hex[:8].upper()}"


def _build_common_header_and_user(
    root_tag: str,
    login: str,
    password: str,
    tax_number: str,
    signature_key: str,
) -> etree._Element:
    now = datetime.now(timezone.utc)
    request_id = _new_request_id()
    timestamp_str = _format_nav_timestamp(now)
    pw_hash = build_password_hash(password)
    req_sig = build_request_signature(request_id, now, signature_key)

    nsmap = {None: NAV_API_NS, "common": NAV_COMMON_NS}
    root = etree.Element(f"{{{NAV_API_NS}}}{root_tag}", nsmap=nsmap)

    header = etree.SubElement(root, f"{{{NAV_COMMON_NS}}}header")
    etree.SubElement(header, f"{{{NAV_COMMON_NS}}}requestId").text = request_id
    etree.SubElement(header, f"{{{NAV_COMMON_NS}}}timestamp").text = timestamp_str
    etree.SubElement(header, f"{{{NAV_COMMON_NS}}}requestVersion").text = "3.0"
    etree.SubElement(header, f"{{{NAV_COMMON_NS}}}headerVersion").text = "1.0"

    user = etree.SubElement(root, f"{{{NAV_COMMON_NS}}}user")
    etree.SubElement(user, f"{{{NAV_COMMON_NS}}}login").text = login
    pw_el = etree.SubElement(user, f"{{{NAV_COMMON_NS}}}passwordHash", cryptoType="SHA-512")
    pw_el.text = pw_hash
    etree.SubElement(user, f"{{{NAV_COMMON_NS}}}taxNumber").text = clean_tax_number_core(tax_number)
    sig_el = etree.SubElement(user, f"{{{NAV_COMMON_NS}}}requestSignature", cryptoType="SHA3-512")
    sig_el.text = req_sig

    sw = etree.SubElement(root, f"{{{NAV_API_NS}}}software")
    etree.SubElement(sw, f"{{{NAV_API_NS}}}softwareId").text = settings.nav_software_id
    etree.SubElement(sw, f"{{{NAV_API_NS}}}softwareName").text = settings.nav_software_name
    etree.SubElement(sw, f"{{{NAV_API_NS}}}softwareOperation").text = "ONLINE_SERVICE"
    etree.SubElement(sw, f"{{{NAV_API_NS}}}softwareMainVersion").text = settings.nav_software_version
    etree.SubElement(sw, f"{{{NAV_API_NS}}}softwareDevName").text = settings.nav_software_dev_name
    etree.SubElement(sw, f"{{{NAV_API_NS}}}softwareDevContact").text = settings.nav_software_dev_contact
    etree.SubElement(sw, f"{{{NAV_API_NS}}}softwareDevCountryCode").text = settings.nav_software_dev_country
    etree.SubElement(sw, f"{{{NAV_API_NS}}}softwareDevTaxNumber").text = clean_tax_number_core(
        settings.nav_software_dev_tax_number
    )
    return root


def build_query_invoice_digest_xml(
    login: str,
    password: str,
    tax_number: str,
    signature_key: str,
    direction: str,
    date_from: date,
    date_to: date,
    page: int = 1,
) -> bytes:
    root = _build_common_header_and_user(
        "QueryInvoiceDigestRequest", login, password, tax_number, signature_key
    )
    etree.SubElement(root, f"{{{NAV_API_NS}}}page").text = str(page)
    etree.SubElement(root, f"{{{NAV_API_NS}}}invoiceDirection").text = direction

    query = etree.SubElement(root, f"{{{NAV_API_NS}}}invoiceQueryParams")
    mandatory = etree.SubElement(query, f"{{{NAV_API_NS}}}mandatoryQueryParams")
    issue_date = etree.SubElement(mandatory, f"{{{NAV_API_NS}}}invoiceIssueDate")
    etree.SubElement(issue_date, f"{{{NAV_API_NS}}}dateFrom").text = date_from.isoformat()
    etree.SubElement(issue_date, f"{{{NAV_API_NS}}}dateTo").text = date_to.isoformat()

    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def build_query_invoice_data_xml(
    login: str,
    password: str,
    tax_number: str,
    signature_key: str,
    invoice_number: str,
    direction: str,
    supplier_tax_number: Optional[str] = None,
) -> bytes:
    root = _build_common_header_and_user(
        "QueryInvoiceDataRequest", login, password, tax_number, signature_key
    )
    q = etree.SubElement(root, f"{{{NAV_API_NS}}}invoiceNumberQuery")
    etree.SubElement(q, f"{{{NAV_API_NS}}}invoiceNumber").text = invoice_number
    etree.SubElement(q, f"{{{NAV_API_NS}}}invoiceDirection").text = direction
    if direction == "INBOUND" and supplier_tax_number:
        etree.SubElement(q, f"{{{NAV_API_NS}}}supplierTaxNumber").text = clean_tax_number_core(
            supplier_tax_number
        )
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def build_token_exchange_xml(
    login: str,
    password: str,
    tax_number: str,
    signature_key: str,
) -> bytes:
    """NAV 3.0 TokenExchangeRequest XML (nav-gov-hu/Online-Invoice)."""
    root = _build_common_header_and_user(
        "TokenExchangeRequest", login, password, tax_number, signature_key
    )
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def decrypt_exchange_token(encoded_token_b64: str, exchange_key: str) -> str:
    """NAV 3.0 AES-128-ECB + PKCS7 exchangeToken dekódolás a cserekulccsal."""
    key_bytes = exchange_key.encode("utf-8")
    if len(key_bytes) not in (16, 24, 32):
        raise NavApiError("A NAV cserekulcsnak (exchangeKey) pontosan 16 bájtnak kell lennie (AES-128).")
    cipher_bytes = base64.b64decode(encoded_token_b64)
    cipher = Cipher(algorithms.AES(key_bytes), modes.ECB())
    decryptor = cipher.decryptor()
    padded = decryptor.update(cipher_bytes) + decryptor.finalize()
    unpadder = sym_padding.PKCS7(128).unpadder()
    plain = unpadder.update(padded) + unpadder.finalize()
    return plain.decode("utf-8")


def build_query_taxpayer_xml(
    login: str,
    password: str,
    tax_number: str,
    signature_key: str,
    target_tax_number: str,
) -> bytes:
    """NAV 3.0 QueryTaxpayerRequest XML."""
    root = _build_common_header_and_user(
        "QueryTaxpayerRequest", login, password, tax_number, signature_key
    )
    etree.SubElement(root, f"{{{NAV_API_NS}}}taxNumber").text = clean_tax_number_core(target_tax_number)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def build_query_invoice_chain_digest_xml(
    login: str,
    password: str,
    tax_number: str,
    signature_key: str,
    invoice_number: str,
    direction: str,
    supplier_tax_number: Optional[str] = None,
    page: int = 1,
) -> bytes:
    """NAV 3.0 QueryInvoiceChainDigestRequest XML (módosító / sztornó lánc)."""
    root = _build_common_header_and_user(
        "QueryInvoiceChainDigestRequest", login, password, tax_number, signature_key
    )
    etree.SubElement(root, f"{{{NAV_API_NS}}}page").text = str(page)
    q = etree.SubElement(root, f"{{{NAV_API_NS}}}invoiceChainQuery")
    etree.SubElement(q, f"{{{NAV_API_NS}}}invoiceNumber").text = invoice_number
    etree.SubElement(q, f"{{{NAV_API_NS}}}invoiceDirection").text = direction
    if direction == "INBOUND" and supplier_tax_number:
        etree.SubElement(q, f"{{{NAV_API_NS}}}taxNumber").text = clean_tax_number_core(
            supplier_tax_number
        )
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def build_query_invoice_check_xml(
    login: str,
    password: str,
    tax_number: str,
    signature_key: str,
    invoice_number: str,
    direction: str,
    supplier_tax_number: Optional[str] = None,
) -> bytes:
    """NAV 3.0 QueryInvoiceCheckRequest XML."""
    root = _build_common_header_and_user(
        "QueryInvoiceCheckRequest", login, password, tax_number, signature_key
    )
    q = etree.SubElement(root, f"{{{NAV_API_NS}}}invoiceNumberQuery")
    etree.SubElement(q, f"{{{NAV_API_NS}}}invoiceNumber").text = invoice_number
    etree.SubElement(q, f"{{{NAV_API_NS}}}invoiceDirection").text = direction
    if direction == "INBOUND" and supplier_tax_number:
        etree.SubElement(q, f"{{{NAV_API_NS}}}supplierTaxNumber").text = clean_tax_number_core(
            supplier_tax_number
        )
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def _find_text(el: Optional[etree._Element], local_path: str) -> Optional[str]:
    if el is None:
        return None
    parts = local_path.split("/")
    xpath_expr = ".//" + "/".join(f"*[local-name()='{p}']" for p in parts)
    matches = el.xpath(xpath_expr)
    if matches and matches[0].text:
        return matches[0].text.strip()
    return None


def _parse_date(value: Optional[str]) -> Optional[date]:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _parse_decimal(value: Optional[str], default: str = "0.00") -> Decimal:
    if not value:
        return Decimal(default)
    try:
        return Decimal(value.strip())
    except Exception:
        return Decimal(default)


def parse_nav_invoice_xml(
    xml_bytes: bytes,
    direction: str,
    nav_transaction_id: Optional[str] = None,
    source: str = "nav_api",
) -> ParsedNavInvoice:
    root = etree.fromstring(xml_bytes)

    invoice_number = _find_text(root, "invoiceNumber") or "ISMERETLEN"
    issue_date = _parse_date(_find_text(root, "invoiceIssueDate")) or date.today()
    delivery_date = _parse_date(_find_text(root, "invoiceDeliveryDate")) or issue_date
    payment_due_date = _parse_date(_find_text(root, "paymentDate")) or issue_date

    # Partner: INBOUND esetén a szállító (supplierInfo), OUTBOUND esetén a vevő (customerInfo)
    partner_tag = "supplierInfo" if direction == "INBOUND" else "customerInfo"
    partner_nodes = root.xpath(f".//*[local-name()='{partner_tag}']")
    partner_el = partner_nodes[0] if partner_nodes else None

    partner_name = (
        _find_text(partner_el, "supplierName")
        or _find_text(partner_el, "customerName")
        or "Ismeretlen partner"
    )
    taxpayer_id = _find_text(partner_el, "taxpayerId")
    vat_code = _find_text(partner_el, "vatCode")
    county_code = _find_text(partner_el, "countyCode")
    partner_tax_number = None
    if taxpayer_id:
        if vat_code and county_code:
            partner_tax_number = f"{taxpayer_id}-{vat_code}-{county_code}"
        else:
            partner_tax_number = taxpayer_id

    partner_eu_vat = _find_text(partner_el, "communityVatNumber")
    partner_country = _find_text(partner_el, "countryCode") or "HU"
    partner_zip = _find_text(partner_el, "postalCode")
    partner_city = _find_text(partner_el, "city")
    partner_address = _find_text(partner_el, "additionalAddressDetail")
    if not partner_address:
        street = _find_text(partner_el, "streetName") or ""
        pub = _find_text(partner_el, "publicPlaceCategory") or ""
        num = _find_text(partner_el, "number") or ""
        combined = " ".join(x for x in [street, pub, num] if x).strip()
        partner_address = combined or None

    currency = _find_text(root, "currencyCode") or "HUF"
    exchange_rate = _parse_decimal(_find_text(root, "exchangeRate"), "1.0000")
    payment_method = _find_text(root, "paymentMethod") or "TRANSFER"

    net_amount = _parse_decimal(
        _find_text(root, "invoiceNetAmount") or _find_text(root, "invoiceNetAmountHUF")
    )
    vat_amount = _parse_decimal(
        _find_text(root, "invoiceVatAmount") or _find_text(root, "invoiceVatAmountHUF")
    )
    gross_amount = _parse_decimal(
        _find_text(root, "invoiceGrossAmount") or _find_text(root, "invoiceGrossAmountHUF")
    )
    if gross_amount == Decimal("0.00") and (net_amount != 0 or vat_amount != 0):
        gross_amount = net_amount + vat_amount

    vat_pct = _find_text(root, "vatPercentage")
    vat_exemption = _find_text(root, "vatExemption/case") or _find_text(root, "vatExemption")
    if vat_pct:
        try:
            pct_val = Decimal(vat_pct) * Decimal("100")
            vat_rate = str(int(pct_val)) if pct_val == int(pct_val) else str(pct_val.normalize())
        except Exception:
            vat_rate = "27"
    elif vat_exemption:
        vat_rate = vat_exemption[:16]
    else:
        vat_rate = "AAM" if vat_amount == 0 else "27"

    return ParsedNavInvoice(
        direction=direction,
        invoice_number=invoice_number,
        issue_date=issue_date,
        delivery_date=delivery_date,
        payment_due_date=payment_due_date,
        partner_name=partner_name,
        partner_tax_number=partner_tax_number,
        partner_eu_vat=partner_eu_vat,
        partner_country=partner_country,
        partner_zip=partner_zip,
        partner_city=partner_city,
        partner_address=partner_address,
        net_amount=net_amount,
        vat_amount=vat_amount,
        gross_amount=gross_amount,
        currency=currency,
        exchange_rate=exchange_rate,
        vat_rate=vat_rate,
        payment_method=payment_method,
        nav_transaction_id=nav_transaction_id,
        raw_xml=xml_bytes.decode("utf-8", errors="replace"),
        source=source,
    )


class NavOnlineSzamlaClient:
    """NAV Online Számla 3.0 API kliens (valós TEST/PROD és beépített DEMO móddal)."""

    def __init__(
        self,
        env: str,
        tax_number: str,
        login: Optional[str] = None,
        password: Optional[str] = None,
        signature_key: Optional[str] = None,
        exchange_key: Optional[str] = None,
    ):
        self.env = env
        self.tax_number = tax_number
        self.login = login or ""
        self.password = password or ""
        self.signature_key = signature_key or ""
        self.exchange_key = exchange_key or ""

    def _post_xml(self, path: str, payload: bytes) -> etree._Element:
        base_url = NAV_ENDPOINTS.get(self.env)
        if not base_url:
            raise NavApiError(f"Ismeretlen NAV környezet: {self.env}")
        if self.env == "prod" and os.environ.get("NAV_LIVE_CALLS", "0").strip().lower() not in _LIVE_FLAG:
            raise NavApiError(
                "Az éles NAV hívás le van tiltva (NAV_LIVE_CALLS=0). "
                "Kapcsold be a szerveren, ha valódi bevallási adatot akarsz küldeni."
            )

        url = f"{base_url}/{path}"
        headers = {
            "Content-Type": "application/xml; charset=UTF-8",
            "Accept": "application/xml",
        }
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.post(url, content=payload, headers=headers)
        except httpx.RequestError as exc:
            raise NavApiError(f"NAV kommunikációs hiba: {exc}") from exc

        try:
            root = etree.fromstring(resp.content)
        except etree.XMLSyntaxError as exc:
            raise NavApiError(f"Érvénytelen XML válasz a NAV-tól (HTTP {resp.status_code}).") from exc

        func_code = _find_text(root, "result/funcCode")
        if resp.status_code >= 400 or (func_code and func_code != "OK"):
            err_code = _find_text(root, "result/errorCode") or f"HTTP_{resp.status_code}"
            err_msg = _find_text(root, "result/message") or "Ismeretlen NAV hiba"
            raise NavApiError(f"NAV hiba ({err_code}): {err_msg}")

        return root

    def _require_credentials(self, need_exchange_key: bool = False) -> None:
        if not self.login or not self.password or not self.signature_key:
            raise NavApiError(
                "Éles vagy teszt NAV híváshoz add meg a technikai felhasználónevet, jelszót és aláírókulcsot!"
            )
        if need_exchange_key and not self.exchange_key:
            raise NavApiError("A /tokenExchange híváshoz a NAV cserekulcs (exchangeKey) is szükséges!")

    def token_exchange(self) -> dict[str, Any]:
        """NAV 3.0 /tokenExchange – kapcsolat és kulcsok (aláíró + cserekulcs) ellenőrzése."""
        if self.env == "demo":
            now = datetime.now(timezone.utc)
            return {
                "ok": True,
                "env": "demo",
                "token_preview": "DEMO-TOKEN-****-OK",
                "valid_from": _format_nav_timestamp(now),
                "valid_to": _format_nav_timestamp(now + timedelta(minutes=5)),
                "message": "NAV 3.0 kapcsolat rendben (DEMO szimulátor mód).",
            }

        self._require_credentials(need_exchange_key=True)
        payload = build_token_exchange_xml(
            login=self.login,
            password=self.password,
            tax_number=self.tax_number,
            signature_key=self.signature_key,
        )
        resp = self._post_xml("tokenExchange", payload)
        encoded = _find_text(resp, "encodedExchangeToken")
        valid_from = _find_text(resp, "tokenValidityFrom")
        valid_to = _find_text(resp, "tokenValidityTo")
        if not encoded:
            raise NavApiError("A NAV válasz nem tartalmazott encodedExchangeToken mezőt.")
        plain_token = decrypt_exchange_token(encoded, self.exchange_key)
        masked = f"{plain_token[:6]}...{plain_token[-4:]}" if len(plain_token) > 10 else "***"
        return {
            "ok": True,
            "env": self.env,
            "token_preview": masked,
            "valid_from": valid_from,
            "valid_to": valid_to,
            "message": f"Sikeres NAV 3.0 tokenExchange ({self.env.upper()}) – aláírókulcs és cserekulcs is érvényes!",
        }

    def query_taxpayer(self, target_tax_number: str) -> dict[str, Any]:
        """NAV 3.0 /queryTaxpayer – magyar adószám ellenőrzése és cégadatok lekérdezése."""
        core = clean_tax_number_core(target_tax_number)
        if len(core) != 8:
            raise NavApiError("A lekérdezendő magyar adószám törzsszáma pontosan 8 számjegy legyen!")

        if self.env == "demo":
            return {
                "valid": True,
                "env": "demo",
                "tax_number_core": core,
                "tax_number_full": f"{core}-2-41",
                "taxpayer_name": f"Demo Partner {core[:4]} Kft.",
                "taxpayer_short_name": f"Demo {core[:4]} Kft.",
                "vat_code": "2",
                "county_code": "41",
                "incorporation": "ORGANIZATION",
                "postal_code": "1117",
                "city": "Budapest",
                "address": "1117 Budapest, Infopark sétány 1.",
            }

        self._require_credentials()
        payload = build_query_taxpayer_xml(
            login=self.login,
            password=self.password,
            tax_number=self.tax_number,
            signature_key=self.signature_key,
            target_tax_number=core,
        )
        resp = self._post_xml("queryTaxpayer", payload)
        validity = (_find_text(resp, "taxpayerValidity") or "").lower() == "true"
        if not validity:
            return {
                "valid": False,
                "env": self.env,
                "tax_number_core": core,
                "message": "Az adószám nem érvényes vagy nem található a NAV nyilvántartásában.",
            }

        name = _find_text(resp, "taxpayerData/taxpayerName") or ""
        short_name = _find_text(resp, "taxpayerData/taxpayerShortName") or name
        vat_code = _find_text(resp, "taxpayerData/taxNumberDetail/vatCode") or ""
        county_code = _find_text(resp, "taxpayerData/taxNumberDetail/countyCode") or ""
        full_tax = f"{core}-{vat_code}-{county_code}" if vat_code and county_code else core
        incorp = _find_text(resp, "taxpayerData/incorporation") or ""

        zip_code = _find_text(resp, "taxpayerData/taxpayerAddressList/taxpayerAddressItem/taxpayerAddress/postalCode") or ""
        city = _find_text(resp, "taxpayerData/taxpayerAddressList/taxpayerAddressItem/taxpayerAddress/city") or ""
        street = _find_text(resp, "taxpayerData/taxpayerAddressList/taxpayerAddressItem/taxpayerAddress/streetName") or ""
        pub = _find_text(resp, "taxpayerData/taxpayerAddressList/taxpayerAddressItem/taxpayerAddress/publicPlaceCategory") or ""
        num = _find_text(resp, "taxpayerData/taxpayerAddressList/taxpayerAddressItem/taxpayerAddress/number") or ""
        addr_line = " ".join(x for x in [zip_code, city, street, pub, num] if x).strip()

        return {
            "valid": True,
            "env": self.env,
            "tax_number_core": core,
            "tax_number_full": full_tax,
            "taxpayer_name": name,
            "taxpayer_short_name": short_name,
            "vat_code": vat_code,
            "county_code": county_code,
            "incorporation": incorp,
            "postal_code": zip_code,
            "city": city,
            "address": addr_line,
        }

    def query_invoice_chain_digest(
        self,
        invoice_number: str,
        direction: str,
        supplier_tax_number: Optional[str] = None,
    ) -> dict[str, Any]:
        """NAV 3.0 /queryInvoiceChainDigest – számla módosítási / sztornó lánc lekérdezése."""
        if self.env == "demo":
            return {
                "env": "demo",
                "invoice_number": invoice_number,
                "direction": direction,
                "elements": [
                    {
                        "invoice_number": invoice_number,
                        "invoice_operation": "CREATE",
                        "ins_date": _format_nav_timestamp(datetime.now(timezone.utc)),
                        "transaction_id": "DEMO-CHAIN-0001",
                        "original_request_version": "3.0",
                    }
                ],
            }

        self._require_credentials()
        payload = build_query_invoice_chain_digest_xml(
            login=self.login,
            password=self.password,
            tax_number=self.tax_number,
            signature_key=self.signature_key,
            invoice_number=invoice_number,
            direction=direction,
            supplier_tax_number=supplier_tax_number,
        )
        resp = self._post_xml("queryInvoiceChainDigest", payload)
        elems = []
        for node in resp.xpath(".//*[local-name()='invoiceChainElement']"):
            elems.append(
                {
                    "invoice_number": _find_text(node, "invoiceChainDigest/invoiceNumber"),
                    "invoice_operation": _find_text(node, "invoiceChainDigest/invoiceOperation"),
                    "ins_date": _find_text(node, "invoiceChainDigest/insDate"),
                    "transaction_id": _find_text(node, "invoiceChainDigest/transactionId"),
                    "original_request_version": _find_text(node, "invoiceChainDigest/originalRequestVersion"),
                }
            )
        return {
            "env": self.env,
            "invoice_number": invoice_number,
            "direction": direction,
            "elements": elems,
        }

    def query_invoice_check(
        self,
        invoice_number: str,
        direction: str,
        supplier_tax_number: Optional[str] = None,
    ) -> dict[str, Any]:
        """NAV 3.0 /queryInvoiceCheck – számla meglétének ellenőrzése a NAV rendszerében."""
        if self.env == "demo":
            return {
                "env": "demo",
                "invoice_number": invoice_number,
                "direction": direction,
                "exists_in_nav": True,
            }

        self._require_credentials()
        payload = build_query_invoice_check_xml(
            login=self.login,
            password=self.password,
            tax_number=self.tax_number,
            signature_key=self.signature_key,
            invoice_number=invoice_number,
            direction=direction,
            supplier_tax_number=supplier_tax_number,
        )
        resp = self._post_xml("queryInvoiceCheck", payload)
        exists = (_find_text(resp, "invoiceCheckResult") or "").lower() == "true"
        return {
            "env": self.env,
            "invoice_number": invoice_number,
            "direction": direction,
            "exists_in_nav": exists,
        }

    def fetch_invoices(
        self,
        date_from: date,
        date_to: date,
        direction: str = "BOTH",
    ) -> list[ParsedNavInvoice]:
        directions = ["OUTBOUND", "INBOUND"] if direction == "BOTH" else [direction]

        if self.env == "demo":
            return self._generate_demo_invoices(date_from, date_to, directions)

        if not self.login or not self.password or not self.signature_key:
            raise NavApiError(
                "Éles vagy teszt NAV szinkronhoz add meg a technikai felhasználónevet, jelszót és aláírókulcsot!"
            )

        results: list[ParsedNavInvoice] = []
        for dir_item in directions:
            page = 1
            while True:
                digest_xml = build_query_invoice_digest_xml(
                    login=self.login,
                    password=self.password,
                    tax_number=self.tax_number,
                    signature_key=self.signature_key,
                    direction=dir_item,
                    date_from=date_from,
                    date_to=date_to,
                    page=page,
                )
                digest_resp = self._post_xml("queryInvoiceDigest", digest_xml)
                available_page = int(_find_text(digest_resp, "availablePage") or "1")
                digests = digest_resp.xpath(".//*[local-name()='invoiceDigest']")

                for dg in digests:
                    inv_num = _find_text(dg, "invoiceNumber")
                    supplier_tax = _find_text(dg, "supplierTaxNumber")
                    tx_id = _find_text(dg, "transactionId")
                    if not inv_num:
                        continue
                    data_xml = build_query_invoice_data_xml(
                        login=self.login,
                        password=self.password,
                        tax_number=self.tax_number,
                        signature_key=self.signature_key,
                        invoice_number=inv_num,
                        direction=dir_item,
                        supplier_tax_number=supplier_tax,
                    )
                    data_resp = self._post_xml("queryInvoiceData", data_xml)
                    b64_data = _find_text(data_resp, "invoiceData")
                    compressed = (_find_text(data_resp, "compressedContentIndicator") or "").lower() == "true"
                    if not b64_data:
                        continue
                    raw_bytes = base64.b64decode(b64_data)
                    if compressed:
                        raw_bytes = gzip.decompress(raw_bytes)
                    results.append(
                        parse_nav_invoice_xml(
                            raw_bytes,
                            direction=dir_item,
                            nav_transaction_id=tx_id,
                            source="nav_api",
                        )
                    )

                if page >= available_page:
                    break
                page += 1

        return results

    def _generate_demo_invoices(
        self,
        date_from: date,
        date_to: date,
        directions: list[str],
    ) -> list[ParsedNavInvoice]:
        """Valós NAV 3.0 XML szerkezetű demó számlák generálása teszteléshez."""
        span_days = max(1, (date_to - date_from).days)
        year = date_to.year
        core_tax = clean_tax_number_core(self.tax_number) or "12345678"

        samples = [
            {
                "direction": "OUTBOUND",
                "num": f"KSZ-{year}-00101",
                "offset": 1,
                "partner": "Duna Tech Kft.",
                "tax": "23456789",
                "vat": "2",
                "county": "41",
                "zip": "1117",
                "city": "Budapest",
                "addr": "Infopark sétány 1.",
                "net": "250000.00",
                "vat_amt": "67500.00",
                "gross": "317500.00",
                "vat_pct": "0.27",
                "curr": "HUF",
                "rate": "1.0000",
                "pay": "TRANSFER",
            },
            {
                "direction": "OUTBOUND",
                "num": f"KSZ-{year}-00102",
                "offset": min(5, span_days),
                "partner": "Alpok Digital GmbH",
                "tax": "00000000",
                "eu_vat": "ATU12345678",
                "country": "AT",
                "zip": "1010",
                "city": "Wien",
                "addr": "Stephansplatz 3.",
                "net": "1200.00",
                "vat_amt": "0.00",
                "gross": "1200.00",
                "vat_pct": "",
                "vat_ex": "KBAET",
                "curr": "EUR",
                "rate": "398.5000",
                "pay": "TRANSFER",
            },
            {
                "direction": "INBOUND",
                "num": f"SZALL-{year}-8841",
                "offset": min(2, span_days),
                "partner": "Magyar Telekom Nyrt.",
                "tax": "10773381",
                "vat": "2",
                "county": "44",
                "zip": "1097",
                "city": "Budapest",
                "addr": "Könyves Kálmán krt. 36.",
                "net": "18500.00",
                "vat_amt": "4995.00",
                "gross": "23495.00",
                "vat_pct": "0.27",
                "curr": "HUF",
                "rate": "1.0000",
                "pay": "TRANSFER",
            },
            {
                "direction": "INBOUND",
                "num": f"MOL-{year}-44219",
                "offset": min(7, span_days),
                "partner": "MOL Nyrt.",
                "tax": "10625790",
                "vat": "4",
                "county": "44",
                "zip": "1117",
                "city": "Budapest",
                "addr": "Dombóvári út 28.",
                "net": "24803.15",
                "vat_amt": "6696.85",
                "gross": "31500.00",
                "vat_pct": "0.27",
                "curr": "HUF",
                "rate": "1.0000",
                "pay": "CARD",
            },
            {
                "direction": "INBOUND",
                "num": f"IRODA-{year}-0592",
                "offset": min(10, span_days),
                "partner": "Pannon Irodaszer Bt.",
                "tax": "28910452",
                "vat": "2",
                "county": "13",
                "zip": "2040",
                "city": "Budaörs",
                "addr": "Szabadság út 12.",
                "net": "42000.00",
                "vat_amt": "2100.00",
                "gross": "44100.00",
                "vat_pct": "0.05",
                "curr": "HUF",
                "rate": "1.0000",
                "pay": "CASH",
            },
        ]

        parsed: list[ParsedNavInvoice] = []
        for idx, s in enumerate(samples, start=1):
            if s["direction"] not in directions:
                continue
            inv_date = min(date_to, date_from + timedelta(days=s["offset"]))
            due_date = inv_date + timedelta(days=8)
            country = s.get("country", "HU")
            eu_vat_xml = (
                f"<communityVatNumber>{s['eu_vat']}</communityVatNumber>" if s.get("eu_vat") else ""
            )
            vat_rate_xml = (
                f"<vatPercentage>{s['vat_pct']}</vatPercentage>"
                if s.get("vat_pct")
                else f"<vatExemption><case>{s.get('vat_ex', 'AAM')}</case></vatExemption>"
            )

            if s["direction"] == "OUTBOUND":
                supplier_xml = f"""
                <supplierInfo>
                    <supplierTaxNumber>
                        <taxpayerId>{core_tax}</taxpayerId>
                        <vatCode>2</vatCode>
                        <countyCode>41</countyCode>
                    </supplierTaxNumber>
                    <supplierName>Saját Vállalkozás</supplierName>
                </supplierInfo>
                <customerInfo>
                    <customerVatStatus>DOMESTIC</customerVatStatus>
                    <customerVatData>
                        <customerTaxNumber>
                            <taxpayerId>{s['tax']}</taxpayerId>
                            <vatCode>{s.get('vat', '2')}</vatCode>
                            <countyCode>{s.get('county', '41')}</countyCode>
                        </customerTaxNumber>
                        {eu_vat_xml}
                    </customerVatData>
                    <customerName>{s['partner']}</customerName>
                    <customerAddress>
                        <simpleAddress>
                            <countryCode>{country}</countryCode>
                            <postalCode>{s['zip']}</postalCode>
                            <city>{s['city']}</city>
                            <additionalAddressDetail>{s['addr']}</additionalAddressDetail>
                        </simpleAddress>
                    </customerAddress>
                </customerInfo>
                """
            else:
                supplier_xml = f"""
                <supplierInfo>
                    <supplierTaxNumber>
                        <taxpayerId>{s['tax']}</taxpayerId>
                        <vatCode>{s.get('vat', '2')}</vatCode>
                        <countyCode>{s.get('county', '41')}</countyCode>
                    </supplierTaxNumber>
                    {eu_vat_xml}
                    <supplierName>{s['partner']}</supplierName>
                    <supplierAddress>
                        <simpleAddress>
                            <countryCode>{country}</countryCode>
                            <postalCode>{s['zip']}</postalCode>
                            <city>{s['city']}</city>
                            <additionalAddressDetail>{s['addr']}</additionalAddressDetail>
                        </simpleAddress>
                    </supplierAddress>
                </supplierInfo>
                <customerInfo>
                    <customerName>Saját Vállalkozás</customerName>
                </customerInfo>
                """

            xml_str = f"""<?xml version="1.0" encoding="UTF-8"?>
<InvoiceData xmlns="{NAV_DATA_NS}" xmlns:base="{NAV_BASE_NS}">
    <invoiceNumber>{s['num']}</invoiceNumber>
    <invoiceIssueDate>{inv_date.isoformat()}</invoiceIssueDate>
    <invoiceMain>
        <invoice>
            <invoiceHead>
                {supplier_xml}
                <invoiceDetail>
                    <invoiceCategory>NORMAL</invoiceCategory>
                    <invoiceDeliveryDate>{inv_date.isoformat()}</invoiceDeliveryDate>
                    <currencyCode>{s['curr']}</currencyCode>
                    <exchangeRate>{s['rate']}</exchangeRate>
                    <paymentMethod>{s['pay']}</paymentMethod>
                    <paymentDate>{due_date.isoformat()}</paymentDate>
                </invoiceDetail>
            </invoiceHead>
            <invoiceSummary>
                <summaryNormal>
                    <summaryByVatRate>
                        <vatRate>{vat_rate_xml}</vatRate>
                    </summaryByVatRate>
                    <invoiceNetAmount>{s['net']}</invoiceNetAmount>
                    <invoiceVatAmount>{s['vat_amt']}</invoiceVatAmount>
                </summaryNormal>
                <summaryGrossData>
                    <invoiceGrossAmount>{s['gross']}</invoiceGrossAmount>
                </summaryGrossData>
            </invoiceSummary>
        </invoice>
    </invoiceMain>
</InvoiceData>"""

            parsed.append(
                parse_nav_invoice_xml(
                    xml_str.encode("utf-8"),
                    direction=s["direction"],
                    nav_transaction_id=f"DEMO-NAV-{year}-{idx:04d}",
                    source="nav_demo",
                )
            )
        return parsed
