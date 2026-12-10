"""Baseline: a KönyvelőSegéd kezdő sémája.

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-10

Ez a revízió az induló állapotot rögzíti. A meglévő (create_all-lal létrehozott)
adatbázisokat nem futtatja újra: az alkalmazás indulásakor `alembic stamp head`
adja hozzá a verziótáblát, és csak az utána következő revíziók futnak le.

Új sémaelem hozzáadása innentől:
    alembic revision --autogenerate -m "leírás"
majd a generált fájl átnézése és commitolása.
"""
from alembic import op

from app.database import Base
from app import models  # noqa: F401  (regisztrálja a táblákat a metadata-n)

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A metadata a valós modellállapot; üres adatbázison ez hozza létre a táblákat.
    Base.metadata.create_all(bind=op.get_bind())


def downgrade() -> None:
    # Szándékosan nem töröl semmit: egy baseline visszavonása az összes üzleti
    # adat elvesztését jelentené. Új revízióhoz külön migrációt kell írni.
    pass
