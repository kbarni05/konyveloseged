from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_email: str
    user_name: str


class LoginRequest(BaseModel):
    email: str
    password: str


class ClientBase(BaseModel):
    name: str = Field(..., min_length=2, max_length=255)
    # Az RLB mappanév az adószám első 6 jegye, ezért rövid alak is előfordulhat.
    tax_number: str = Field(..., min_length=1, max_length=32)
    bank_account: Optional[str] = Field(default=None, max_length=64)
    rlb_folder: Optional[str] = Field(default=None, max_length=32)
    eu_vat_number: Optional[str] = None
    address: Optional[str] = None
    contact_name: Optional[str] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    bookkeeping_type: Literal["kettos", "egyszeres"] = "kettos"
    nav_env: Literal["demo", "test", "prod"] = "demo"
    nav_login: Optional[str] = None


class ClientCreate(ClientBase):
    nav_password: Optional[str] = None
    nav_signature_key: Optional[str] = None
    nav_exchange_key: Optional[str] = None


class ClientUpdate(BaseModel):
    name: Optional[str] = None
    tax_number: Optional[str] = None
    bank_account: Optional[str] = None
    rlb_folder: Optional[str] = None
    eu_vat_number: Optional[str] = None
    address: Optional[str] = None
    contact_name: Optional[str] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    bookkeeping_type: Optional[Literal["kettos", "egyszeres"]] = None
    nav_env: Optional[Literal["demo", "test", "prod"]] = None
    nav_login: Optional[str] = None
    nav_password: Optional[str] = None
    nav_signature_key: Optional[str] = None
    nav_exchange_key: Optional[str] = None


class ClientOut(ClientBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    portal_token: str
    has_nav_credentials: bool = False
    last_nav_sync_at: Optional[datetime] = None
    created_at: datetime
    invoice_count: int = 0
    missing_doc_count: int = 0
    unexported_rlb_count: int = 0


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    client_id: int
    category: str
    bank_source: Optional[str] = None
    original_filename: str
    mime_type: str
    file_size: int
    uploaded_by: str
    extracted_invoice_number: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime
    paired_invoice_id: Optional[int] = None
    paired_invoice_number: Optional[str] = None


class InvoiceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    client_id: int
    client_name: Optional[str] = None
    direction: str
    invoice_number: str
    issue_date: date
    delivery_date: Optional[date] = None
    payment_due_date: Optional[date] = None
    partner_name: str
    partner_tax_number: Optional[str] = None
    partner_eu_vat: Optional[str] = None
    partner_country: str
    partner_zip: Optional[str] = None
    partner_city: Optional[str] = None
    partner_address: Optional[str] = None
    net_amount: Decimal
    vat_amount: Decimal
    gross_amount: Decimal
    currency: str
    exchange_rate: Decimal
    vat_rate: str
    payment_method: str
    nav_transaction_id: Optional[str] = None
    source: str
    document_id: Optional[int] = None
    document_filename: Optional[str] = None
    exported_to_rlb: bool
    rlb_exported_at: Optional[datetime] = None
    notes: Optional[str] = None
    created_at: datetime


class InvoicePairRequest(BaseModel):
    document_id: Optional[int] = None


class NavSyncRequest(BaseModel):
    date_from: date
    date_to: date
    direction: Literal["BOTH", "INBOUND", "OUTBOUND"] = "BOTH"


class NavSyncResponse(BaseModel):
    client_id: int
    nav_env: str
    synced_count: int
    created_count: int
    updated_count: int
    auto_paired_count: int
    message: str


class RlbExportRequest(BaseModel):
    client_id: int
    date_from: Optional[date] = None
    date_to: Optional[date] = None
    direction: Literal["BOTH", "OUTBOUND", "INBOUND"] = "BOTH"
    format: Literal["dbf_kettos", "dbf_egyszeres", "csv", "zip_bundle"] = "dbf_kettos"
    only_unexported: bool = False
    mark_as_exported: bool = True
    csv_encoding: Literal["cp1250", "utf-8-sig"] = "cp1250"


class MessageCreate(BaseModel):
    body: str = Field(..., min_length=1, max_length=4000)
    sender_name: Optional[str] = None


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    client_id: int
    sender_role: str
    sender_name: str
    body: str
    created_at: datetime


class DashboardStats(BaseModel):
    total_clients: int
    total_invoices: int
    missing_documents: int
    pending_rlb_export: int
    total_documents: int
    recent_invoices: list[InvoiceOut]


class PortalOverview(BaseModel):
    client_name: str
    tax_number: str
    bank_account: Optional[str] = None
    bookkeeping_type: str
    upload_email: str = ""
    missing_invoices: list[InvoiceOut]
    recent_documents: list[DocumentOut]
    messages: list[MessageOut]
    tasks: list[dict] = []
