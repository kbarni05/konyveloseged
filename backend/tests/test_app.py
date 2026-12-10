import io
import os
import shutil
import struct
import zipfile
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

os.environ["DATABASE_URL"] = "sqlite:///./test_konyveloseged.db"
os.environ["UPLOAD_DIR"] = "./test_uploads"

from app.database import engine  # noqa: E402
from app.main import app  # noqa: E402
from app.services.nav_client import (  # noqa: E402
    build_password_hash,
    build_query_invoice_data_xml,
    build_query_invoice_digest_xml,
    build_request_signature,
)
from app.services.rlb_exporter import _write_dbf  # noqa: E402
from app.services.rlb_importer import DbfFieldSpec, _decode_dbf_value  # noqa: E402


@pytest.fixture(scope="module")
def client():
    if os.path.exists("test_konyveloseged.db"):
        os.remove("test_konyveloseged.db")
    with TestClient(app) as tc:
        yield tc
    engine.dispose()
    if os.path.exists("test_konyveloseged.db"):
        os.remove("test_konyveloseged.db")
    if os.path.exists("test_uploads"):
        shutil.rmtree("test_uploads", ignore_errors=True)


def test_nav_30_signature_and_xml():
    pw_hash = build_password_hash("TesztJelszo123")
    assert len(pw_hash) == 128
    assert pw_hash == pw_hash.upper()

    ts = datetime(2026, 12, 10, 12, 34, 56, tzinfo=timezone.utc)
    sig = build_request_signature("TSTKFT1222564", ts, "Elek65Titkos")
    assert len(sig) == 128
    assert sig == sig.upper()

    digest_xml = build_query_invoice_digest_xml(
        login="techuser",
        password="secret",
        tax_number="12345678-2-41",
        signature_key="sigkey123",
        direction="INBOUND",
        date_from=date(2026, 11, 1),
        date_to=date(2026, 11, 30),
    )
    assert b"QueryInvoiceDigestRequest" in digest_xml
    assert b'cryptoType="SHA3-512"' in digest_xml
    assert b'cryptoType="SHA-512"' in digest_xml
    assert b"<common:taxNumber>12345678</common:taxNumber>" in digest_xml

    data_xml = build_query_invoice_data_xml(
        login="techuser",
        password="secret",
        tax_number="12345678",
        signature_key="sigkey123",
        invoice_number="SZLA-2026-001",
        direction="INBOUND",
        supplier_tax_number="87654321-2-41",
    )
    assert b"QueryInvoiceDataRequest" in data_xml
    assert b"<supplierTaxNumber>87654321</supplierTaxNumber>" in data_xml


def test_full_end_to_end_workflow(client: TestClient):
    # 1. Login
    resp = client.post(
        "/api/auth/login",
        json={"email": "admin@konyveloseged.hu", "password": "admin1234"},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 2. Seeded client exists
    clients_resp = client.get("/api/clients", headers=headers)
    assert clients_resp.status_code == 200
    clients_list = clients_resp.json()
    assert len(clients_list) >= 1
    demo_client = clients_list[0]
    client_id = demo_client["id"]
    portal_token = demo_client["portal_token"]

    # 3. NAV 3.0 Demo Sync
    sync_resp = client.post(
        f"/api/clients/{client_id}/nav-sync",
        headers=headers,
        json={"date_from": "2026-11-01", "date_to": "2026-12-10", "direction": "BOTH"},
    )
    assert sync_resp.status_code == 200
    sync_data = sync_resp.json()
    assert sync_data["created_count"] == 5

    # 4. List invoices & verify XML endpoint
    inv_resp = client.get(f"/api/invoices?client_id={client_id}", headers=headers)
    assert inv_resp.status_code == 200
    invoices = inv_resp.json()
    assert len(invoices) == 5
    first_inv = invoices[0]

    xml_resp = client.get(f"/api/invoices/{first_inv['id']}/xml", headers=headers)
    assert xml_resp.status_code == 200
    assert b"InvoiceData" in xml_resp.content

    # 5. Client Portal overview & auto-pairing upload
    portal_resp = client.get(f"/api/portal/{portal_token}")
    assert portal_resp.status_code == 200
    assert len(portal_resp.json()["missing_invoices"]) == 5

    upload_resp = client.post(
        f"/api/portal/{portal_token}/upload",
        data={"category": "szamla_kep"},
        files={"file": (f"{first_inv['invoice_number']}.pdf", b"%PDF-1.4 dummy", "application/pdf")},
    )
    assert upload_resp.status_code == 201
    assert upload_resp.json()["paired_invoice_number"] == first_inv["invoice_number"]

    # 6. RLB-60 Kettős DBF Export (KSZLAKET.DBF)
    dbf_resp = client.post(
        "/api/rlb/export",
        headers=headers,
        json={
            "client_id": client_id,
            "direction": "BOTH",
            "format": "dbf_kettos",
            "mark_as_exported": False,
        },
    )
    assert dbf_resp.status_code == 200
    dbf_bytes = dbf_resp.content
    assert dbf_bytes[0] == 0x30  # Visual FoxPro, ahogy a valódi RLB-fájlok
    assert dbf_bytes[29] == 0xC8  # Windows-1250 codepage
    num_records = struct.unpack("<I", dbf_bytes[4:8])[0]
    assert num_records == 5

    # 7. RLB-60 CSV Export
    csv_resp = client.post(
        "/api/rlb/export",
        headers=headers,
        json={
            "client_id": client_id,
            "direction": "BOTH",
            "format": "csv",
            "csv_encoding": "cp1250",
            "mark_as_exported": False,
        },
    )
    assert csv_resp.status_code == 200
    csv_text = csv_resp.content.decode("cp1250")
    assert "SZLASZAM;IRANY;KELT;" in csv_text
    assert first_inv["invoice_number"] in csv_text

    # 8. RLB ZIP Bundle with paired PDF
    zip_resp = client.post(
        "/api/rlb/export",
        headers=headers,
        json={
            "client_id": client_id,
            "direction": "BOTH",
            "format": "zip_bundle",
            "mark_as_exported": True,
        },
    )
    assert zip_resp.status_code == 200
    with zipfile.ZipFile(io.BytesIO(zip_resp.content)) as zf:
        names = zf.namelist()
        assert "Vevoszal.DBF" in names
        assert "rlb_import.csv" in names
        assert any(n.startswith("szamlakepek/") for n in names)

    # 9. RLB DBF Schema Inspector (upload)
    inspect_resp = client.post(
        "/api/rlb/inspect/upload",
        headers=headers,
        files={"file": ("KSZLAKET.DBF", dbf_bytes, "application/octet-stream")},
    )
    assert inspect_resp.status_code == 200
    insp = inspect_resp.json()
    assert insp["encoding"] == "cp1250"
    assert insp["record_count"] == 5
    assert insp["diff_vs_kettos"]["missing_in_file"] == []
    assert insp["diff_vs_kettos"]["extra_in_file"] == []

    # 10. RLB DBF Import (reconciling existing NAV invoices)
    imp_resp = client.post(
        "/api/rlb/import/upload",
        headers=headers,
        data={"client_id": str(client_id), "default_direction": "OUTBOUND", "mark_as_booked": "true"},
        files={"file": ("KSZLAKET.DBF", dbf_bytes, "application/octet-stream")},
    )
    assert imp_resp.status_code == 200
    imp_data = imp_resp.json()
    assert imp_data["matched_existing_count"] == 5
    assert imp_data["created_count"] == 0

    # 11. RLB NAS directory listing & NAS import
    from app.config import settings

    nas_tmp = "./test_rlb_nas"
    os.makedirs(nas_tmp, exist_ok=True)
    with open(os.path.join(nas_tmp, "VEVO_2026.DBF"), "wb") as f:
        f.write(dbf_bytes)
    old_nas_dir = settings.rlb_nas_dir
    settings.rlb_nas_dir = nas_tmp
    try:
        nas_list = client.get("/api/rlb/nas/files", headers=headers)
        assert nas_list.status_code == 200
        assert any(item["filename"] == "VEVO_2026.DBF" for item in nas_list.json()["files"])

        nas_insp = client.post(
            "/api/rlb/inspect/nas",
            headers=headers,
            json={"relative_path": "VEVO_2026.DBF"},
        )
        assert nas_insp.status_code == 200
        assert nas_insp.json()["record_count"] == 5

        nas_imp = client.post(
            "/api/rlb/import/nas",
            headers=headers,
            json={
                "client_id": client_id,
                "relative_path": "VEVO_2026.DBF",
                "default_direction": "OUTBOUND",
                "mark_as_booked": True,
            },
        )
        assert nas_imp.status_code == 200
        assert nas_imp.json()["matched_existing_count"] == 5
    finally:
        settings.rlb_nas_dir = old_nas_dir
        shutil.rmtree(nas_tmp, ignore_errors=True)

    # 12. Monthly Closing Matrix & Month Request
    closing_resp = client.get("/api/closing?year=2026", headers=headers)
    assert closing_resp.status_code == 200
    assert len(closing_resp.json()["rows"]) >= 1

    upd_close = client.put(
        f"/api/closing/{client_id}/2026/12",
        headers=headers,
        json={"status": "lezarva", "bank_statement_ok": True, "notes": "December lezárva"},
    )
    assert upd_close.status_code == 200
    assert upd_close.json()["status"] == "lezarva"

    req_month = client.post(f"/api/closing/{client_id}/2026/12/request", headers=headers)
    assert req_month.status_code == 200

    # 13. Tasks & Client Portal visibility
    task_resp = client.post(
        "/api/tasks",
        headers=headers,
        json={
            "client_id": client_id,
            "title": "Revolut CSV feltöltése",
            "category": "bankkivonat",
            "priority": "high",
            "visible_to_client": True,
        },
    )
    assert task_resp.status_code == 201
    portal_after = client.get(f"/api/portal/{portal_token}")
    assert portal_after.status_code == 200
    assert any(t["title"] == "Revolut CSV feltöltése" for t in portal_after.json()["tasks"])
    assert portal_after.json()["upload_email"].startswith("bizonylat+")

    # 14. Foreign / Manual Invoice & Note
    man_resp = client.post(
        "/api/invoices/manual",
        headers=headers,
        json={
            "client_id": client_id,
            "direction": "INBOUND",
            "invoice_number": "META-2026-9991",
            "issue_date": "2026-12-05",
            "partner_name": "Meta Platforms Ireland Ltd.",
            "partner_eu_vat": "IE9692928F",
            "partner_country": "IE",
            "net_amount": "150.00",
            "vat_amount": "0.00",
            "currency": "EUR",
            "exchange_rate": "398.50",
            "vat_rate": "FAD",
            "payment_method": "CARD",
        },
    )
    assert man_resp.status_code == 201
    man_id = man_resp.json()["id"]
    note_resp = client.patch(
        f"/api/invoices/{man_id}/notes",
        headers=headers,
        json={"notes": "Facebook hirdetés"},
    )
    assert note_resp.status_code == 200
    assert note_resp.json()["notes"] == "Facebook hirdetés"

    # 15. Bank Statement CSV Parser & RLB Bank CSV Export
    wise_csv = (
        "Date,Amount,Currency,Description,Payer Name,Payee Name\n"
        "2026-12-01,250000.00,HUF,Szamla kiegyenlites,Duna Tech Kft.,Minta Kft.\n"
        "2026-12-03,-23495.00,HUF,Telekom szamla,Minta Kft.,Magyar Telekom Nyrt.\n"
    ).encode("utf-8")
    bank_doc = client.post(
        "/api/documents/upload",
        headers=headers,
        data={"client_id": str(client_id), "category": "bankkivonat", "bank_source": "Wise"},
        files={"file": ("wise_dec.csv", wise_csv, "text/csv")},
    )
    assert bank_doc.status_code == 201
    bdoc_id = bank_doc.json()["id"]

    parsed_bank = client.post(f"/api/documents/{bdoc_id}/parse-bank", headers=headers)
    assert parsed_bank.status_code == 200
    assert parsed_bank.json()["detected_bank"] == "Wise"
    assert parsed_bank.json()["transaction_count"] == 2

    rlb_bank_csv = client.post(f"/api/documents/{bdoc_id}/export-rlb-bank", headers=headers)
    assert rlb_bank_csv.status_code == 200
    assert b"DATUM;IRANY;PARTNER;KOZLEMENY;OSSZEG;DEVIZA" in rlb_bank_csv.content

    # 16. NAV 3.0 tokenExchange, queryTaxpayer, queryInvoiceCheck, queryInvoiceChainDigest
    nav_test = client.post(f"/api/clients/{client_id}/nav-test", headers=headers)
    assert nav_test.status_code == 200
    assert nav_test.json()["ok"] is True

    nav_tp = client.post(
        f"/api/clients/{client_id}/nav-taxpayer",
        headers=headers,
        json={"tax_number": "10773381-2-44"},
    )
    assert nav_tp.status_code == 200
    assert nav_tp.json()["valid"] is True
    assert nav_tp.json()["tax_number_core"] == "10773381"

    nav_chk = client.get(f"/api/invoices/{first_inv['id']}/nav-check", headers=headers)
    assert nav_chk.status_code == 200
    assert nav_chk.json()["exists_in_nav"] is True

    nav_chain = client.get(f"/api/invoices/{first_inv['id']}/nav-chain", headers=headers)
    assert nav_chain.status_code == 200
    assert len(nav_chain.json()["elements"]) >= 1


def test_nav_30_extra_xml_and_aes_token_decrypt():
    import base64
    from cryptography.hazmat.primitives import padding as sym_padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from app.services.nav_client import (
        build_query_invoice_chain_digest_xml,
        build_query_invoice_check_xml,
        build_query_taxpayer_xml,
        build_token_exchange_xml,
        decrypt_exchange_token,
    )

    assert b"TokenExchangeRequest" in build_token_exchange_xml("u", "p", "12345678", "sig")
    assert b"QueryTaxpayerRequest" in build_query_taxpayer_xml("u", "p", "12345678", "sig", "10773381-2-44")
    assert b"QueryInvoiceChainDigestRequest" in build_query_invoice_chain_digest_xml(
        "u", "p", "12345678", "sig", "INV-1", "OUTBOUND"
    )
    assert b"QueryInvoiceCheckRequest" in build_query_invoice_check_xml(
        "u", "p", "12345678", "sig", "INV-1", "OUTBOUND"
    )

    # AES-128-ECB round-trip test for NAV exchangeToken
    key = "a1b2c3d4e5f6g7h8"
    plain_token = "NAV-EXCHANGE-TOKEN-1234567890"
    padder = sym_padding.PKCS7(128).padder()
    padded = padder.update(plain_token.encode("utf-8")) + padder.finalize()
    enc = Cipher(algorithms.AES(key.encode("utf-8")), modes.ECB()).encryptor()
    ct = enc.update(padded) + enc.finalize()
    assert decrypt_exchange_token(base64.b64encode(ct).decode("ascii"), key) == plain_token


def test_i4_field_decodes_as_signed_integer():
    """A Visual FoxPro integer must not come out as raw bytes."""
    spec = DbfFieldSpec(name="SORSZAM", ftype="I", length=4, decimals=0)
    assert _decode_dbf_value(struct.pack("<i", 42), spec, "cp1250") == 42
    assert _decode_dbf_value(struct.pack("<i", -7), spec, "cp1250") == -7


def test_datetime_field_rejects_implausible_julian_day():
    """A junk Julian day must not raise; the live Vevoszal file hit year 11446."""
    spec = DbfFieldSpec(name="FIDOPONT", ftype="T", length=8, decimals=0)
    assert _decode_dbf_value(struct.pack("<ii", 0x7FFFFFFF, 0), spec, "cp1250") is None
    assert _decode_dbf_value(b"\x00" * 8, spec, "cp1250") is None
    # A real value still decodes: 2020-12-03 00:00:00.
    julian = date(2020, 12, 3).toordinal() - date(4713, 1, 1).toordinal() + 1
    assert _decode_dbf_value(struct.pack("<ii", julian, 0), spec, "cp1250") == datetime(2020, 12, 3)


def test_import_maps_real_rlb_vevoszal_fields(client: TestClient):
    """The real RLB invoice file (Vevoszal.DBF) names its columns differently.

    Regression for the mapping gap found on the live NAS files: PARTNEV,
    NETTOSSZ and BRUTTOSSZ were ignored, so every imported invoice got the
    fallback partner name and a zero/total-only amount.
    """
    login = client.post(
        "/api/auth/login",
        json={"email": "admin@konyveloseged.hu", "password": "admin1234"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    client_list = client.get("/api/clients", headers=headers).json()
    client_id = client_list[0]["id"]

    fields = [
        ("BIZSZAM", "C", 50, 0),
        ("KELT", "D", 8, 0),
        ("PARTNEV", "C", 60, 0),
        ("NETTOSSZ", "N", 12, 0),
        ("AFAOSSZ", "N", 12, 0),
        ("BRUTTOSSZ", "N", 12, 0),
        ("STATUSZ", "C", 1, 0),
    ]
    record = {
        "BIZSZAM": "2020/00001",
        "KELT": date(2020, 12, 3),
        "PARTNEV": "MINTA PARTNER KFT",
        "NETTOSSZ": Decimal("100000"),
        "AFAOSSZ": Decimal("27000"),
        "BRUTTOSSZ": Decimal("127000"),
        "STATUSZ": "V",
    }
    dbf_bytes = _write_dbf(fields, [record])

    upload = client.post(
        "/api/rlb/import/upload",
        headers=headers,
        data={"client_id": str(client_id), "default_direction": "OUTBOUND", "mark_as_booked": "true"},
        files={"file": ("Vevoszal.DBF", dbf_bytes, "application/octet-stream")},
    )
    assert upload.status_code == 200, upload.text
    assert upload.json()["created_count"] == 1

    invoices = client.get(f"/api/invoices?client_id={client_id}", headers=headers).json()
    imported = [i for i in invoices if i["invoice_number"] == "2020/00001"]
    assert len(imported) == 1
    row = imported[0]
    assert row["partner_name"] == "MINTA PARTNER KFT"
    assert Decimal(str(row["net_amount"])) == Decimal("100000")
    assert Decimal(str(row["vat_amount"])) == Decimal("27000")
    assert Decimal(str(row["gross_amount"])) == Decimal("127000")
    assert row["direction"] == "OUTBOUND"


def test_login_sets_httponly_cookie_and_cookie_authenticates(client: TestClient):
    """A token must live in an HttpOnly cookie, not in localStorage."""
    resp = client.post(
        "/api/auth/login",
        json={"email": "admin@konyveloseged.hu", "password": "admin1234"},
    )
    assert resp.status_code == 200
    cookie_header = resp.headers.get("set-cookie", "")
    assert "kg_session=" in cookie_header
    assert "HttpOnly" in cookie_header

    client.cookies.set("kg_session", resp.cookies.get("kg_session"))
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "admin@konyveloseged.hu"
    client.cookies.clear()


def test_cookie_authenticated_write_requires_matching_origin(client: TestClient):
    """CSRF guard: a cookie-authenticated POST from a foreign origin is refused."""
    resp = client.post(
        "/api/auth/login",
        json={"email": "admin@konyveloseged.hu", "password": "admin1234"},
    )
    assert resp.status_code == 200
    client.cookies.set("kg_session", resp.cookies.get("kg_session"))

    blocked = client.post(
        "/api/clients",
        json={"name": "Csaló Kft.", "tax_number": "11111111-1-11", "bookkeeping_type": "kettos"},
        headers={"Origin": "https://evil.example"},
    )
    assert blocked.status_code == 403

    allowed = client.post(
        "/api/clients",
        json={"name": "Rendben Kft.", "tax_number": "22222222-2-22", "bookkeeping_type": "kettos"},
        headers={"Origin": "http://testserver"},
    )
    assert allowed.status_code == 201
    client.cookies.clear()


def test_proxy_forwarded_host_without_port_is_still_same_origin(client: TestClient):
    """A TLS-t végző proxy port nélkül továbbítja a Host fejlécet.

    Ilyenkor az Origin (https://host:8446) és a Host (host) szövegesen eltér, de
    ugyanarról az originről van szó — ezt nem szabad elutasítani.
    """
    resp = client.post(
        "/api/auth/login",
        json={"email": "admin@konyveloseged.hu", "password": "admin1234"},
    )
    assert resp.status_code == 200
    client.cookies.set("kg_session", resp.cookies.get("kg_session"))

    ok = client.post(
        "/api/clients",
        json={"name": "Proxy Kft.", "tax_number": "55555555-5-55", "bookkeeping_type": "kettos"},
        headers={"Origin": "http://testserver:8446", "Host": "testserver"},
    )
    assert ok.status_code == 201, ok.text
    client.cookies.clear()


def test_login_is_rate_limited_after_repeated_failures(client: TestClient):
    """Five bad passwords lock the IP+email pair for a while."""
    payload = {"email": "lockout-probe@example.com", "password": "wrong-password"}
    codes = [client.post("/api/auth/login", json=payload).status_code for _ in range(5)]
    assert codes == [401, 401, 401, 401, 401]
    blocked = client.post("/api/auth/login", json=payload)
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


def test_state_changing_actions_are_audited(client: TestClient):
    """Every important write leaves an audit row with the actor."""
    from app.database import SessionLocal
    from app.models import AuditLog

    login = client.post(
        "/api/auth/login",
        json={"email": "admin@konyveloseged.hu", "password": "admin1234"},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    created = client.post(
        "/api/clients",
        headers=headers,
        json={"name": "Audit Kft.", "tax_number": "33333333-3-33", "bookkeeping_type": "kettos"},
    )
    assert created.status_code == 201

    db = SessionLocal()
    try:
        rows = db.query(AuditLog).filter(AuditLog.action == "client_created").all()
        assert rows, "no audit row for client_created"
        assert any(row.actor == "admin@konyveloseged.hu" for row in rows)
    finally:
        db.close()


REAL_VEVOSZAL_LAYOUT = [
    ("SORSZAM", "C", 16), ("STATUSZ", "C", 1), ("VSZFSZ", "C", 8), ("KELT", "D", 8),
    ("TELJ", "D", 8), ("AFAESED", "D", 8), ("FIZHAT", "D", 8), ("FIZMOD", "N", 1),
    ("MSZ", "C", 10), ("BIZSZAM", "C", 50), ("PARTKOD", "N", 7), ("PARTNEV", "C", 60),
    ("MEGJEGYZES", "C", 40), ("NETTOSSZ", "N", 12), ("AFAOSSZ", "N", 12),
    ("BRUTTOSSZ", "N", 12), ("REND", "L", 1), ("RENDEZVE", "N", 12),
    ("UTRENDDAT", "D", 8), ("RSORSZAM", "C", 16), ("CSAKPU", "L", 1),
    ("EIDOSZAK", "L", 1), ("DEVIZA", "L", 1), ("PUAFA", "L", 1),
    ("ARFOLYAM", "N", 12), ("ERTEK", "N", 12), ("DEVNEM", "C", 3),
    ("DEVREND", "N", 12), ("AKTREND", "N", 12), ("DEVAKTREND", "N", 12),
    ("ELTEROAFA", "L", 1), ("KIVALASZT", "L", 1), ("GUID", "C", 32),
    ("TETAFA", "L", 1), ("KORREKCIO", "L", 1), ("EBIZSZAM", "C", 50),
    ("EKELTE", "D", 8), ("ETELJ", "D", 8), ("ENETTO", "N", 12), ("EAFA", "N", 12),
    ("TAFAELTER", "L", 1), ("TAFAOSSZ", "N", 12), ("TALAP", "N", 12),
    ("TELJTET", "D", 8), ("CBID", "I", 4), ("KONYVDAT", "T", 8),
    ("SZOVEG", "C", 254), ("VEGSZAMLA", "L", 1), ("VEGSZNETTO", "N", 12),
    ("VEGSZAFA", "N", 12), ("IELHAT", "L", 1),
]


def test_export_dbf_matches_the_real_vevoszal_structure():
    """The exported file must be byte-layout compatible with RLB's Vevoszal.DBF."""
    from app.services.rlb_exporter import export_rlb_dbf_kettos

    data = export_rlb_dbf_kettos([])
    header = data[:32]
    header_len = int.from_bytes(header[8:10], "little")
    record_len = int.from_bytes(header[10:12], "little")
    assert header[29] == 0xC8, "cp1250 language driver expected"
    # A valódi RLB-fájlok Visual FoxPro 0x30-asak, 263 bájtos backlinkkel a
    # "kettos.dbc" konténerhez kötve; a fejléc- és rekordhossz ugyanaz.
    assert header[0] == 0x30, "Visual FoxPro table expected"
    assert header_len == 1928 and record_len == 817
    assert data[1665:1675] == b"kettos.dbc"

    fields, offset = [], 32
    while offset < header_len - 1:
        desc = data[offset : offset + 32]
        if desc[:1] == b"\x0d":
            break
        name = desc[:11].split(b"\x00")[0].decode("ascii")
        fields.append((name, desc[11:12].decode("ascii"), desc[16], desc[17]))
        offset += 32

    assert [(n, t, ln) for n, t, ln, _ in fields] == REAL_VEVOSZAL_LAYOUT
    assert record_len == 1 + sum(f[2] for f in fields)


def test_exported_dbf_can_be_read_back_by_the_importer(client: TestClient):
    """Export -> import round trip keeps the invoice number and the amounts."""
    from app.services.rlb_exporter import export_rlb_dbf_kettos
    from app.services.rlb_importer import read_dbf_bytes

    login = client.post(
        "/api/auth/login",
        json={"email": "admin@konyveloseged.hu", "password": "admin1234"},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    created = client.post(
        "/api/clients",
        headers=headers,
        json={"name": "Kör Kft.", "tax_number": "44444444-4-44", "bookkeeping_type": "kettos"},
    )
    client_id = created.json()["id"]
    inv = client.post(
        "/api/invoices/manual",
        headers=headers,
        json={
            "client_id": client_id,
            "direction": "OUTBOUND",
            "invoice_number": "2026/00042",
            "partner_name": "Kör Kft.",
            "issue_date": "2026-03-04",
            "delivery_date": "2026-03-04",
            "payment_due_date": "2026-03-18",
            "currency": "HUF",
            "net_amount": 100000,
            "vat_amount": 27000,
            "gross_amount": 127000,
            "vat_rate": "27",
        },
    )
    assert inv.status_code == 201, inv.text

    res = client.post(
        "/api/rlb/export",
        headers=headers,
        json={"client_id": client_id, "format": "dbf_kettos"},
    )
    assert res.status_code == 200, res.text
    assert "attachment" in res.headers.get("content-disposition", "")

    parsed = read_dbf_bytes(res.content)
    assert parsed.num_records == 1
    row = parsed.records[0]
    assert row["BIZSZAM"].strip() == "2026/00042"
    assert int(float(row["BRUTTOSSZ"])) == 127000
    assert row["STATUSZ"].strip() == "V"


def test_otp_style_pdf_blob_is_split_into_transactions():
    """Folyó szövegű (OTP) kivonat: dátum/összeg párokból bontunk tételt."""
    from app.services.bank_parser import _parse_pdf_blob

    blob = (
        "5415069045 2026.01.05. K£rtyatranzakcië -500.000,00"
        "2026.01.05. Referencia: 214T 500.000,00 HUF Kp felv©t"
        "5415069061 2026.01.06. ADtutalADs +250.000,00"
        "2026.01.06. Referencia: 215T 250.000,00 HUF Utal"
    )
    rows = _parse_pdf_blob(blob)
    assert len(rows) == 2
    assert rows[0][0] == "2026.01.05"
    assert rows[0][1] == "Kártyatranzakció"
    assert str(rows[0][2]) == "-500000.00"
    assert str(rows[1][2]) == "250000.00"
