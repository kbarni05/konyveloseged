"""Az ügyfél banki számlaszáma a kivonat alapján történő azonosításhoz.

Revision ID: 0002_client_bank_account
Revises: 0001_baseline
"""
import sqlalchemy as sa
from alembic import op

revision = "0002_client_bank_account"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A baseline create_all-lal hozza létre a táblákat, ezért egy friss
    # adatbázison az oszlop már létezhet: csak akkor adjuk hozzá, ha nincs.
    from sqlalchemy import inspect

    columns = {c["name"] for c in inspect(op.get_bind()).get_columns("clients")}
    if "bank_account" in columns:
        return
    op.add_column("clients", sa.Column("bank_account", sa.String(length=64), nullable=True))
    op.create_index("ix_clients_bank_account", "clients", ["bank_account"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_clients_bank_account", table_name="clients")
    op.drop_column("clients", "bank_account")
