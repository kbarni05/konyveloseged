"""Az RLB mappanév tárolása az ügyfélnél (nem azonos az adószámmal).

Revision ID: 0003_client_rlb_folder
Revises: 0002_client_bank_account
"""
import sqlalchemy as sa
from alembic import op

revision = "0003_client_rlb_folder"
down_revision = "0002_client_bank_account"
branch_labels = None
depends_on = None


def upgrade() -> None:
    from sqlalchemy import inspect

    columns = {c["name"] for c in inspect(op.get_bind()).get_columns("clients")}
    if "rlb_folder" in columns:
        return
    op.add_column("clients", sa.Column("rlb_folder", sa.String(length=32), nullable=True))


def downgrade() -> None:
    op.drop_column("clients", "rlb_folder")
