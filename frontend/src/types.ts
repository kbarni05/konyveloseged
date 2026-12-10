export interface Client {
  id: number;
  name: string;
  tax_number: string;
  bank_account?: string | null;
  eu_vat_number?: string | null;
  address?: string | null;
  contact_name?: string | null;
  contact_email?: string | null;
  contact_phone?: string | null;
  bookkeeping_type: "kettos" | "egyszeres";
  nav_env: "demo" | "test" | "prod";
  nav_login?: string | null;
  portal_token: string;
  has_nav_credentials: boolean;
  last_nav_sync_at?: string | null;
  created_at: string;
  invoice_count: number;
  missing_doc_count: number;
  unexported_rlb_count: number;
}

export interface Invoice {
  id: number;
  client_id: number;
  client_name?: string | null;
  direction: "OUTBOUND" | "INBOUND";
  invoice_number: string;
  issue_date: string;
  delivery_date?: string | null;
  payment_due_date?: string | null;
  partner_name: string;
  partner_tax_number?: string | null;
  partner_eu_vat?: string | null;
  partner_country: string;
  partner_zip?: string | null;
  partner_city?: string | null;
  partner_address?: string | null;
  net_amount: string;
  vat_amount: string;
  gross_amount: string;
  currency: string;
  exchange_rate: string;
  vat_rate: string;
  payment_method: string;
  nav_transaction_id?: string | null;
  source: string;
  document_id?: number | null;
  document_filename?: string | null;
  exported_to_rlb: boolean;
  rlb_exported_at?: string | null;
  notes?: string | null;
  created_at: string;
}

export interface DocumentItem {
  id: number;
  client_id: number;
  category: string;
  bank_source?: string | null;
  original_filename: string;
  mime_type: string;
  file_size: number;
  uploaded_by: string;
  extracted_invoice_number?: string | null;
  notes?: string | null;
  created_at: string;
  paired_invoice_id?: number | null;
  paired_invoice_number?: string | null;
}

export interface MessageItem {
  id: number;
  client_id: number;
  sender_role: "accountant" | "client" | "system";
  sender_name: string;
  body: string;
  created_at: string;
}

export interface DashboardStats {
  total_clients: number;
  total_invoices: number;
  missing_documents: number;
  pending_rlb_export: number;
  total_documents: number;
  recent_invoices: Invoice[];
}

export interface TaskItem {
  id: number;
  client_id: number;
  client_name?: string | null;
  title: string;
  description?: string | null;
  category: string;
  due_date?: string | null;
  priority: "low" | "normal" | "high";
  status: "open" | "in_progress" | "done";
  visible_to_client: boolean;
  created_at: string;
}

export interface MonthlyClosingCell {
  month: number;
  status: "ures" | "hianyos" | "feltoltve" | "lezarva";
  invoice_count: number;
  missing_doc_count: number;
  unexported_rlb_count: number;
  bank_statement_count: number;
  bank_statement_ok: boolean;
  notes?: string | null;
}

export interface MonthlyClosingRow {
  client_id: number;
  client_name: string;
  tax_number: string;
  portal_token: string;
  bookkeeping_type: string;
  months: MonthlyClosingCell[];
}

export interface PortalOverview {
  client_name: string;
  tax_number: string;
  bookkeeping_type: string;
  upload_email?: string;
  missing_invoices: Invoice[];
  recent_documents: DocumentItem[];
  messages: MessageItem[];
  tasks?: TaskItem[];
}
