import os
from contextlib import asynccontextmanager
from datetime import date, timedelta

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import Base, SessionLocal, engine
from app.models import Client, Message, TaskItem, User
from app.routers import auth, clients, closing, documents, invoices, portal, tasks
from app.security import hash_password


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
    Base.metadata.create_all(bind=engine)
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
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(clients.router)
app.include_router(closing.router)
app.include_router(tasks.router)
app.include_router(invoices.router)
app.include_router(documents.router)
app.include_router(portal.router)


@app.get("/health")
def health():
    return {"status": "ok", "service": "konyveloseged-api"}
