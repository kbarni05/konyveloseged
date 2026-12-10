import os
from contextlib import asynccontextmanager
from datetime import date, timedelta

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import Base, SessionLocal, engine
from app.models import Client, Message, TaskItem, User
from app.routers import auth, clients, closing, documents, invoices, portal, publish, tasks
from app.security import hash_password


def run_migrations() -> None:
    """Sémafrissítés Alembic-kel, a meglévő adatbázis megtartásával.

    Két eset van:
      * üres adatbázis  -> a baseline revízió létrehozza a táblákat;
      * már létező séma -> a verziótábla hiányzik, ezért előbb „stamp head”
        történik (nem futtatunk újra létrehozást), utána jönnek az új revíziók.
    Így egy régi, create_all-lal készült telepítés is átveszi a migrációs rendszert.
    """
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import inspect

    base_dir = Path(__file__).resolve().parents[1]
    config = Config(str(base_dir / "alembic.ini"))
    config.set_main_option("script_location", str(base_dir / "migrations"))

    tables = set(inspect(engine).get_table_names())
    if "alembic_version" not in tables and "users" in tables:
        command.stamp(config, "head")
    command.upgrade(config, "head")


def _seed_initial_data() -> None:
    db = SessionLocal()
    try:
        admin = db.query(User).filter(User.email == settings.admin_email.lower()).first()
        if not admin:
            admin = User(
                email=settings.admin_email.lower(),
                full_name=settings.admin_name,
                hashed_password=hash_password(settings.admin_password),
                is_active=True,
            )
            db.add(admin)

        if db.query(Client).count() == 0:
            demo_client = Client(
                name="Minta Vállalkozás Kft.",
                tax_number="12345678-2-41",
                eu_vat_number="HU12345678",
                address="1117 Budapest, Budafoki út 56.",
                contact_name="Kovács Péter",
                contact_email="peter@mintavallalkozas.hu",
                contact_phone="+36 30 123 4567",
                bookkeeping_type="kettos",
                nav_env="demo",
            )
            db.add(demo_client)
            db.flush()
            db.add(
                Message(
                    client_id=demo_client.id,
                    sender_role="accountant",
                    sender_name=settings.admin_name,
                    body="Üdvözöljük a KönyvelőSegéd ügyfélportálon! Itt töltheti fel a hiányzó számlaképeket és bankkivonatokat (OTP, Wise, Revolut).",
                )
            )
            db.add(
                TaskItem(
                    client_id=demo_client.id,
                    title="Aktuális havi bankkivonat (OTP / Wise / Revolut) beküldése",
                    category="bankkivonat",
                    due_date=date.today() + timedelta(days=5),
                    priority="high",
                    status="open",
                    visible_to_client=True,
                )
            )
            db.add(
                TaskItem(
                    client_id=demo_client.id,
                    title="ÁFA bevallás előkészítése és számlaképek egyeztetése",
                    category="afa",
                    due_date=date.today() + timedelta(days=10),
                    priority="normal",
                    status="in_progress",
                    visible_to_client=True,
                )
            )

        db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_: FastAPI):
    os.makedirs(settings.upload_dir, exist_ok=True)
    run_migrations()
    _seed_initial_data()
    yield


app = FastAPI(
    title="KönyvelőSegéd API",
    description="ÜgyfélSegéd-szerű bizonylatbekérő és számlakezelő platform NAV Online Számla 3.0 és RLB-60 integrációval.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    # A böngésző ugyanarról az originről szolgálja ki az SPA-t (nginx), ezért a
    # lista szűk. A '*' + allow_credentials kombináció érvénytelen és veszélyes
    # volt: bármely oldal hívhatta volna az API-t a felhasználó nevében.
    allow_origins=[
        origin.strip()
        for origin in os.environ.get(
            "ALLOWED_ORIGINS",
            "https://10.8.0.50:8446,http://10.8.0.50:8080,https://10.8.0.50:8080",
        ).split(",")
        if origin.strip()
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def same_origin_guard(request, call_next):
    """CSRF-védelem a süti-alapú munkamenethez.

    Ha a kérés HttpOnly sütivel hitelesít (nem Authorization fejléccel), akkor
    minden módosító kérésnek ugyanarról az originről kell jönnie. A fejléces
    (CLI) hívásokat ez nem érinti, mert azok nem küldenek sütit.
    """
    if (
        request.method in ("POST", "PUT", "PATCH", "DELETE")
        and request.cookies.get("kg_session")
        and not request.headers.get("authorization")
        # A nyilvános ügyfélportál tokenes (nem sütis) hitelesítésű, ezért ott a
        # böngésző nem küld feltétlenül Origin fejlécet — ezt a felületet nem
        # érintheti a süti-alapú CSRF-védelem. A belépés pedig épp sütit hoz
        # létre, tehát egy korábbi süti jelenléte nem utal csalásra.
        and not request.url.path.startswith("/api/portal/")
        and request.url.path != "/api/auth/login"
    ):
        origin = request.headers.get("origin") or request.headers.get("referer") or ""
        if not origin:
            from fastapi.responses import JSONResponse

            return JSONResponse(status_code=403, content={"detail": "Hiányzó Origin fejléc."})

        # Csak a hosztnevet hasonlítjuk (séma és port nélkül): a TLS-t egy
        # proxy végzi, ami a Host fejlécet port nélkül továbbítja ($host), ezért
        # a szigorú "origin == Host" összevetés minden böngészős írást elutasított.
        from urllib.parse import urlparse

        def _hostname(value: str) -> str:
            if not value:
                return ""
            parsed = urlparse(value if "//" in value else f"//{value}")
            return (parsed.hostname or "").lower()

        allowed_hosts = {
            _hostname(request.headers.get("host", "")),
            _hostname(request.headers.get("x-forwarded-host", "")),
            _hostname(request.headers.get("x-real-host", "")),
        }
        for item in os.environ.get(
            "ALLOWED_ORIGINS",
            "https://10.8.0.50:8446,http://10.8.0.50:8080,https://10.8.0.50:8080",
        ).split(","):
            allowed_hosts.add(_hostname(item.strip()))
        allowed_hosts.discard("")

        if _hostname(origin) not in allowed_hosts:
            from fastapi.responses import JSONResponse

            return JSONResponse(status_code=403, content={"detail": "Érvénytelen kérés-forrás."})
    return await call_next(request)

app.include_router(auth.router)
app.include_router(publish.router)
app.include_router(clients.router)
app.include_router(closing.router)
app.include_router(tasks.router)
app.include_router(invoices.router)
app.include_router(documents.router)
app.include_router(portal.router)


@app.get("/health")
def health():
    return {"status": "ok", "service": "konyveloseged-api"}
