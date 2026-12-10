import secrets
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def generate_portal_token() -> str:
    return secrets.token_urlsafe(24)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Client(Base):
    __tablename__ = "clients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    tax_number: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    # A bankkivonat alapján történő azonosításhoz (normalizált: csak számjegyek).
    # Az RLB cégmappa neve (belső azonosító, nem az adószám).
    rlb_folder: Mapped[Optional[str]] = mapped_column(String(32), index=True, nullable=True)
    bank_account: Mapped[Optional[str]] = mapped_column(String(64), index=True, unique=True, nullable=True)
    eu_vat_number: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    address: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    contact_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    contact_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    contact_phone: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    # RLB könyvelési mód: "kettos" (KSZLAKET.DBF) vagy "egyszeres" (KSZAMLAK.DBF)
    bookkeeping_type: Mapped[str] = mapped_column(String(32), default="kettos", nullable=False)

    # NAV Online Számla 3.0 beállítások: "demo" | "test" | "prod"
    nav_env: Mapped[str] = mapped_column(String(16), default="demo", nullable=False)
    nav_login: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    nav_password_enc: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    nav_signature_key_enc: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    nav_exchange_key_enc: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    last_nav_sync_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Ügyfél Portál egyedi megosztható token
    portal_token: Mapped[str] = mapped_column(
        String(64), unique=True, index=True, default=generate_portal_token, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    invoices: Mapped[list["Invoice"]] = relationship(
        "Invoice", back_populates="client", cascade="all, delete-orphan"
    )
    documents: Mapped[list["Document"]] = relationship(
        "Document", back_populates="client", cascade="all, delete-orphan"
    )
    messages: Mapped[list["Message"]] = relationship(
        "Message", back_populates="client", cascade="all, delete-orphan"
    )
    closings: Mapped[list["MonthlyClosing"]] = relationship(
        "MonthlyClosing", back_populates="client", cascade="all, delete-orphan"
    )
    tasks: Mapped[list["TaskItem"]] = relationship(
        "TaskItem", back_populates="client", cascade="all, delete-orphan"
    )


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), index=True)
    # szamla_kep | bankkivonat | nyugta | szerzodes | egyeb
    category: Mapped[str] = mapped_column(String(32), default="szamla_kep", nullable=False)
    bank_source: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)  # OTP, Wise, Revolut, K&H, stb.
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), default="application/octet-stream")
    file_size: Mapped[int] = mapped_column(Integer, default=0)
    uploaded_by: Mapped[str] = mapped_column(String(32), default="accountant")  # accountant | client
    extracted_invoice_number: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    client: Mapped["Client"] = relationship("Client", back_populates="documents")
    invoices: Mapped[list["Invoice"]] = relationship("Invoice", back_populates="document")


class Invoice(Base):
    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint("client_id", "invoice_number", "direction", name="uq_client_inv_dir"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), index=True)
    # OUTBOUND (kimenő / vevő) | INBOUND (bejövő / szállító)
    direction: Mapped[str] = mapped_column(String(16), index=True, nullable=False)
    invoice_number: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    issue_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    delivery_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    payment_due_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    partner_name: Mapped[str] = mapped_column(String(255), nullable=False)
    partner_tax_number: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    partner_eu_vat: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    partner_country: Mapped[str] = mapped_column(String(8), default="HU")
    partner_zip: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    partner_city: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    partner_address: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    net_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0.00"))
    vat_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0.00"))
    gross_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0.00"))
    currency: Mapped[str] = mapped_column(String(8), default="HUF")
    exchange_rate: Mapped[Decimal] = mapped_column(Numeric(12, 4), default=Decimal("1.0000"))
    vat_rate: Mapped[str] = mapped_column(String(16), default="27")
    # TRANSFER | CASH | CARD | COD | OTHER
    payment_method: Mapped[str] = mapped_column(String(32), default="TRANSFER")

    nav_transaction_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    source: Mapped[str] = mapped_column(String(32), default="nav_api")  # nav_api | nav_demo | manual
    raw_xml: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    document_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    exported_to_rlb: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    rlb_exported_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    client: Mapped["Client"] = relationship("Client", back_populates="invoices")
    document: Mapped[Optional["Document"]] = relationship("Document", back_populates="invoices")


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), index=True)
    sender_role: Mapped[str] = mapped_column(String(32), nullable=False)  # accountant | client | system
    sender_name: Mapped[str] = mapped_column(String(128), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    client: Mapped["Client"] = relationship("Client", back_populates="messages")


class MonthlyClosing(Base):
    __tablename__ = "monthly_closings"
    __table_args__ = (
        UniqueConstraint("client_id", "year", "month", name="uq_client_year_month"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), index=True)
    year: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    month: Mapped[int] = mapped_column(Integer, nullable=False)
    # hianyos | feltoltve | lezarva
    status: Mapped[str] = mapped_column(String(24), default="hianyos", nullable=False)
    bank_statement_ok: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    client: Mapped["Client"] = relationship("Client", back_populates="closings")


class TaskItem(Base):
    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # afa | bankkivonat | ber | hianypotlas | eves_zaras | egyeb
    category: Mapped[str] = mapped_column(String(32), default="hianypotlas", nullable=False)
    due_date: Mapped[Optional[date]] = mapped_column(Date, index=True, nullable=True)
    # low | normal | high
    priority: Mapped[str] = mapped_column(String(16), default="normal", nullable=False)
    # open | in_progress | done
    status: Mapped[str] = mapped_column(String(24), default="open", nullable=False)
    visible_to_client: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    client: Mapped["Client"] = relationship("Client", back_populates="tasks")


class AuditLog(Base):
    """Minden állapotváltoztató művelet nyoma (ki, mit, mikor, melyik objektumon)."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    actor: Mapped[str] = mapped_column(String(255), nullable=False, default="system")
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    object_type: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    object_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    ip: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
