// A munkamenet HttpOnly sütiben él (a backend állítja be), ezért a böngésző
// JavaScriptje nem látja és nem is tárolhatja a tokent. A localStorage-alapú
// tárolás XSS esetén ellopható volt; ez a váltás azt szünteti meg.
// A régi hívási felület megmarad, hogy a lapok ne törjenek el.
let sessionActive = false;

export function getToken(): string | null {
  return null;
}

export function setToken(_token: string) {
  sessionActive = true;
}

export function clearToken() {
  sessionActive = false;
}

export function isSessionActive(): boolean {
  return sessionActive;
}

async function request<T>(path: string, options: RequestInit = {}, auth = true): Promise<T> {
  const headers = new Headers(options.headers || {});
  if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(path, { ...options, headers, credentials: "include" });
  if (res.status === 401 && auth) {
    sessionActive = false;
    window.location.href = "/login";
    throw new Error("Munkamenet lejárt");
  }
  if (!res.ok) {
    let msg = `Hiba (${res.status})`;
    try {
      const data = await res.json();
      if (data.detail) msg = data.detail;
    } catch {
      // ignore
    }
    throw new Error(msg);
  }
  if (res.status === 204) return undefined as T;
  return res.json();
}

export const api = {
  login: (email: string, password: string) =>
    request<{ access_token: string; user_email: string; user_name: string }>(
      "/api/auth/login",
      { method: "POST", body: JSON.stringify({ email, password }) },
      false
    ),
  me: () => request<{ id: number; email: string; full_name: string }>("/api/auth/me"),
  logout: () => request<{ ok: boolean }>("/api/auth/logout", { method: "POST" }),
  dashboard: () => request<import("./types").DashboardStats>("/api/dashboard"),
  listClients: () => request<import("./types").Client[]>("/api/clients"),
  createClient: (data: Record<string, unknown>) =>
    request<import("./types").Client>("/api/clients", {
      method: "POST",
      body: JSON.stringify(data),
    }),
  updateClient: (id: number, data: Record<string, unknown>) =>
    request<import("./types").Client>(`/api/clients/${id}`, {
      method: "PUT",
      body: JSON.stringify(data),
    }),
  deleteClient: (id: number) => request<void>(`/api/clients/${id}`, { method: "DELETE" }),
  syncNav: (id: number, payload: { date_from: string; date_to: string; direction: string }) =>
    request<{ message: string; created_count: number; updated_count: number; auto_paired_count: number }>(
      `/api/clients/${id}/nav-sync`,
      { method: "POST", body: JSON.stringify(payload) }
    ),
  testNavConnection: (id: number) =>
    request<{ ok: boolean; env: string; token_preview: string; valid_to?: string; message: string }>(
      `/api/clients/${id}/nav-test`,
      { method: "POST" }
    ),
  queryNavTaxpayer: (id: number, tax_number: string) =>
    request<{
      valid: boolean;
      env: string;
      tax_number_core: string;
      tax_number_full?: string;
      taxpayer_name?: string;
      taxpayer_short_name?: string;
      address?: string;
      message?: string;
    }>(`/api/clients/${id}/nav-taxpayer`, {
      method: "POST",
      body: JSON.stringify({ tax_number }),
    }),
  getInvoiceNavChain: (invoiceId: number) =>
    request<{
      env: string;
      invoice_number: string;
      direction: string;
      elements: {
        invoice_number: string;
        invoice_operation: string;
        ins_date: string;
        transaction_id: string;
        original_request_version: string;
      }[];
    }>(`/api/invoices/${invoiceId}/nav-chain`),
  checkInvoiceNav: (invoiceId: number) =>
    request<{ env: string; invoice_number: string; direction: string; exists_in_nav: boolean }>(
      `/api/invoices/${invoiceId}/nav-check`
    ),
  requestMissingDocs: (id: number) =>
    request<import("./types").MessageItem>(`/api/clients/${id}/request-missing`, {
      method: "POST",
    }),
  getClientMessages: (id: number) =>
    request<import("./types").MessageItem[]>(`/api/clients/${id}/messages`),
  sendClientMessage: (id: number, body: string) =>
    request<import("./types").MessageItem>(`/api/clients/${id}/messages`, {
      method: "POST",
      body: JSON.stringify({ body }),
    }),
  listInvoices: (params: Record<string, string>) => {
    const qs = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v !== "" && v !== undefined)
    ).toString();
    return request<import("./types").Invoice[]>(`/api/invoices${qs ? `?${qs}` : ""}`);
  },
  pairInvoice: (invoiceId: number, documentId: number | null) =>
    request<import("./types").Invoice>(`/api/invoices/${invoiceId}/pair`, {
      method: "POST",
      body: JSON.stringify({ document_id: documentId }),
    }),
  createManualInvoice: (payload: Record<string, unknown>) =>
    request<import("./types").Invoice>("/api/invoices/manual", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateInvoiceNotes: (invoiceId: number, notes: string) =>
    request<import("./types").Invoice>(`/api/invoices/${invoiceId}/notes`, {
      method: "PATCH",
      body: JSON.stringify({ notes }),
    }),
  // Havi zárás mátrix
  getClosingMatrix: (year: number) =>
    request<{ year: number; rows: import("./types").MonthlyClosingRow[] }>(
      `/api/closing?year=${year}`
    ),
  updateClosing: (
    clientId: number,
    year: number,
    month: number,
    payload: { status: string; bank_statement_ok?: boolean; notes?: string }
  ) =>
    request(`/api/closing/${clientId}/${year}/${month}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  requestMonthMaterials: (clientId: number, year: number, month: number) =>
    request<{ id: number; message: string }>(`/api/closing/${clientId}/${year}/${month}/request`, {
      method: "POST",
    }),
  // Feladatok és határidők
  listTasks: (params: Record<string, string> = {}) => {
    const qs = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v !== "" && v !== undefined)
    ).toString();
    return request<import("./types").TaskItem[]>(`/api/tasks${qs ? `?${qs}` : ""}`);
  },
  createTask: (payload: Record<string, unknown>) =>
    request<import("./types").TaskItem>("/api/tasks", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateTask: (id: number, payload: Record<string, unknown>) =>
    request<import("./types").TaskItem>(`/api/tasks/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  deleteTask: (id: number) => request<void>(`/api/tasks/${id}`, { method: "DELETE" }),
  // Bankkivonat feldolgozás
  parseBankDocument: (docId: number) =>
    request<{
      detected_bank: string;
      format: string;
      transaction_count: number;
      total_credit: string;
      total_debit: string;
      net_change: string;
      transactions: {
        booking_date: string;
        partner: string;
        description: string;
        amount: string;
        currency: string;
        direction: string;
      }[];
    }>(`/api/documents/${docId}/parse-bank`, { method: "POST" }),
  exportBankRlbCsv: async (docId: number, encoding = "cp1250") => {
    const token = getToken();
    const res = await fetch(`/api/documents/${docId}/export-rlb-bank?encoding=${encoding}`, {
      method: "POST",
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) throw new Error("Banki RLB CSV export sikertelen");
    const blob = await res.blob();
    const cd = res.headers.get("Content-Disposition") || "";
    const match = cd.match(/filename="([^"]+)"/);
    const filename = match ? match[1] : "rlb_bank.csv";
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
  listDocuments: (clientId?: number) =>
    request<import("./types").DocumentItem[]>(
      `/api/documents${clientId ? `?client_id=${clientId}` : ""}`
    ),
  uploadDocument: (form: FormData) =>
    request<import("./types").DocumentItem>("/api/documents/upload", {
      method: "POST",
      body: form,
    }),
  deleteDocument: (id: number) => request<void>(`/api/documents/${id}`, { method: "DELETE" }),
  suggestClient: (id: number) =>
    request<{
      identity: { owner_name?: string | null; account?: string | null; period?: string | null };
      match: { client_id: number; client_name: string; reason: string } | null;
      reason: string;
      preview?: {
        kind: string;
        bank?: string;
        format?: string;
        transactions?: number;
        credit?: string;
        debit?: string;
        net?: string;
        period?: string;
        target?: string;
        identified?: boolean;
        first_rows?: { booking_date: string; description: string; amount: string }[];
      } | null;
    }>(`/api/documents/${id}/suggest-client`),
  unpublishDocument: (id: number) =>
    request<{ removed: boolean; path: string }>(`/api/documents/${id}/unpublish`, {
      method: "POST",
    }),
  publishDocument: (id: number, payload: Record<string, unknown>) =>
    request<{ path: string; client_name: string; identified: boolean }>(
      `/api/documents/${id}/publish`,
      { method: "POST", body: JSON.stringify(payload) }
    ),
  previewRlb: (payload: Record<string, unknown>) =>
    request<import("./types").Invoice[]>("/api/rlb/preview", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getRlbNasFiles: () =>
    request<{
      nas_dir: string;
      available: boolean;
      files: { relative_path: string; filename: string; size_bytes: number; modified_at: string }[];
    }>("/api/rlb/nas/files"),
  inspectRlbUpload: (form: FormData) =>
    request<Record<string, unknown>>("/api/rlb/inspect/upload", {
      method: "POST",
      body: form,
    }),
  inspectRlbNas: (relative_path: string) =>
    request<Record<string, unknown>>("/api/rlb/inspect/nas", {
      method: "POST",
      body: JSON.stringify({ relative_path }),
    }),
  importRlbUpload: (form: FormData) =>
    request<{
      filename: string;
      total_records: number;
      created_count: number;
      matched_existing_count: number;
      skipped_count: number;
      message: string;
    }>("/api/rlb/import/upload", {
      method: "POST",
      body: form,
    }),
  importRlbNas: (payload: {
    client_id: number;
    relative_path: string;
    default_direction: string;
    mark_as_booked: boolean;
  }) =>
    request<{
      filename: string;
      total_records: number;
      created_count: number;
      matched_existing_count: number;
      skipped_count: number;
      message: string;
    }>("/api/rlb/import/nas", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  exportRlb: async (payload: Record<string, unknown>) => {
    const res = await fetch("/api/rlb/export", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      credentials: "include",
    });
    if (!res.ok) {
      let msg = "RLB export sikertelen";
      try {
        const d = await res.json();
        if (d.detail) msg = d.detail;
      } catch {
        // ignore
      }
      throw new Error(msg);
    }
    const blob = await res.blob();
    const cd = res.headers.get("Content-Disposition") || "";
    const match = cd.match(/filename="([^"]+)"/);
    const filename = match ? match[1] : "rlb_export.bin";
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
  downloadProtected: async (url: string, fallbackName: string) => {
    const res = await fetch(url, { credentials: "include" });
    if (!res.ok) throw new Error("Letöltés sikertelen");
    const blob = await res.blob();
    const objUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = objUrl;
    a.download = fallbackName;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(objUrl);
  },
  // Ügyfél Portál (token alapú, bejelentkezés nélkül)
  getPortal: (token: string) =>
    request<import("./types").PortalOverview>(`/api/portal/${token}`, {}, false),
  portalUpload: (token: string, form: FormData) =>
    request<import("./types").DocumentItem>(
      `/api/portal/${token}/upload`,
      { method: "POST", body: form },
      false
    ),
  portalSendMessage: (token: string, body: string, sender_name?: string) =>
    request<import("./types").MessageItem>(
      `/api/portal/${token}/messages`,
      { method: "POST", body: JSON.stringify({ body, sender_name }) },
      false
    ),
};
