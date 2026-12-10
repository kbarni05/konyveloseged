import React, { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import {
  AlertTriangle,
  Building2,
  CalendarClock,
  CheckCircle2,
  Copy,
  FileText,
  Landmark,
  Mail,
  Send,
  Upload,
} from "lucide-react";
import { api } from "../api";
import { ThemeToggle } from "../ThemeContext";
import { PortalOverview } from "../types";

export default function ClientPortalPage() {
  const { token } = useParams<{ token: string }>();
  const [data, setData] = useState<PortalOverview | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [category, setCategory] = useState("bankkivonat");
  const [bankSource, setBankSource] = useState("OTP");
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);

  const [msgText, setMsgText] = useState("");

  const load = () => {
    if (!token) return;
    api
      .getPortal(token)
      .then(setData)
      .catch((err) => setError(err instanceof Error ? err.message : "Érvénytelen portál link"));
  };

  useEffect(() => {
    load();
  }, [token]);

  const uploadForInvoice = async (invoiceId: number, selectedFile: File) => {
    if (!token) return;
    const fd = new FormData();
    fd.append("category", "szamla_kep");
    fd.append("invoice_id", String(invoiceId));
    fd.append("file", selectedFile);
    await api.portalUpload(token, fd);
    setNotice("Számlakép sikeresen feltöltve és párosítva!");
    load();
  };

  const handleGeneralUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !file) return;
    setUploading(true);
    try {
      const fd = new FormData();
      fd.append("category", category);
      if (category === "bankkivonat") fd.append("bank_source", bankSource);
      fd.append("file", file);
      const doc = await api.portalUpload(token, fd);
      setNotice(
        doc.paired_invoice_number
          ? `Feltöltve és automatikusan párosítva: ${doc.paired_invoice_number}`
          : "Bizonylat sikeresen beküldve a könyvelőnek!"
      );
      setFile(null);
      load();
    } finally {
      setUploading(false);
    }
  };

  const handleSendMessage = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !msgText.trim()) return;
    await api.portalSendMessage(token, msgText.trim());
    setMsgText("");
    load();
  };

  if (error) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-100 dark:bg-slate-950 p-4">
        <div className="bg-white dark:bg-slate-900 p-8 rounded-2xl shadow max-w-md text-center">
          <AlertTriangle className="w-10 h-10 text-red-500 mx-auto mb-3" />
          <h1 className="text-lg font-bold text-slate-900 dark:text-white">Portál nem elérhető</h1>
          <p className="text-sm text-slate-600 dark:text-slate-400 mt-1">{error}</p>
        </div>
      </div>
    );
  }

  if (!data) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50 dark:bg-slate-950 text-slate-500">
        Betöltés...
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-slate-950 text-slate-900 dark:text-slate-100 transition-colors">
      <header className="bg-indigo-700 dark:bg-indigo-950 text-white py-5 px-4 shadow">
        <div className="max-w-5xl mx-auto flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-white/15 flex items-center justify-center">
              <Building2 className="w-6 h-6" />
            </div>
            <div>
              <h1 className="text-lg font-bold">{data.client_name} – Ügyfél Portál</h1>
              <p className="text-xs text-indigo-100">
                Adószám: {data.tax_number} • Bizonylat- és bankkivonat beküldés
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-xs bg-white/15 px-3 py-1.5 rounded-full font-medium">
              KönyvelőSegéd Portál
            </span>
            <ThemeToggle compact />
          </div>
        </div>
      </header>

      <main className="max-w-5xl mx-auto p-4 sm:p-6 space-y-6">
        {notice && (
          <div className="p-4 rounded-xl bg-emerald-50 dark:bg-emerald-950/60 border border-emerald-200 dark:border-emerald-800 text-emerald-800 dark:text-emerald-200 text-sm flex items-center gap-2">
            <CheckCircle2 className="w-5 h-5" /> {notice}
          </div>
        )}

        {/* Egyedi bizonylat-beküldő e-mail cím */}
        {data.upload_email && (
          <div className="bg-indigo-50 dark:bg-indigo-950/40 border border-indigo-200 dark:border-indigo-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3 text-sm">
            <div className="flex items-center gap-2.5 text-indigo-900 dark:text-indigo-200">
              <Mail className="w-4 h-4 shrink-0" />
              <span>
                Egyedi számlabeküldő e-mail címed:{" "}
                <strong className="font-mono">{data.upload_email}</strong>
              </span>
            </div>
            <button
              onClick={() => {
                navigator.clipboard.writeText(data.upload_email || "");
                setNotice("Beküldő e-mail cím másolva!");
              }}
              className="inline-flex items-center gap-1 px-3 py-1.5 bg-white dark:bg-slate-900 border border-indigo-200 dark:border-indigo-700 rounded-lg text-xs font-semibold text-indigo-700 dark:text-indigo-300"
            >
              <Copy className="w-3.5 h-3.5" /> Másolás
            </button>
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <div className="lg:col-span-2 space-y-6">
            {/* Aktuális teendők / határidők */}
            {data.tasks && data.tasks.length > 0 && (
              <section className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-5 space-y-3">
                <h2 className="font-bold text-slate-900 dark:text-white flex items-center gap-2">
                  <CalendarClock className="w-5 h-5 text-amber-500" /> Aktuális teendők és határidők
                </h2>
                <div className="space-y-2">
                  {data.tasks.map((t) => (
                    <div
                      key={t.id}
                      className="p-3 rounded-lg bg-slate-50 dark:bg-slate-800/60 flex items-center justify-between gap-2 text-sm"
                    >
                      <span className="font-medium text-slate-800 dark:text-slate-100">{t.title}</span>
                      {t.due_date && (
                        <span className="text-xs font-mono text-amber-700 dark:text-amber-300 bg-amber-50 dark:bg-amber-950/60 px-2 py-0.5 rounded-full">
                          {t.due_date}
                        </span>
                      )}
                    </div>
                  ))}
                </div>
              </section>
            )}

            {/* Hiányzó NAV számlaképek */}
            <section className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 overflow-hidden">
              <div className="px-5 py-4 border-b border-slate-200 dark:border-slate-800">
                <h2 className="font-bold text-slate-900 dark:text-white">
                  Hiányzó számlaképek ({data.missing_invoices.length} db)
                </h2>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  A NAV-ból beérkezett számlák, amelyekhez még várjuk a PDF-et vagy telefonos fotót.
                </p>
              </div>

              {data.missing_invoices.length === 0 ? (
                <div className="p-6 text-center text-emerald-700 dark:text-emerald-300 text-sm flex items-center justify-center gap-2">
                  <CheckCircle2 className="w-5 h-5" /> Minden számlakép feltöltve, köszönjük!
                </div>
              ) : (
                <div className="divide-y divide-slate-100 dark:divide-slate-800">
                  {data.missing_invoices.map((inv) => (
                    <div
                      key={inv.id}
                      className="p-4 flex flex-wrap items-center justify-between gap-3 hover:bg-slate-50 dark:hover:bg-slate-800/40"
                    >
                      <div>
                        <div className="font-mono font-semibold text-slate-900 dark:text-white text-sm">
                          {inv.invoice_number}
                        </div>
                        <div className="text-xs text-slate-600 dark:text-slate-400">
                          {inv.partner_name} • Kelt: {inv.issue_date} •{" "}
                          <strong className="text-slate-900 dark:text-white">
                            {Number(inv.gross_amount).toLocaleString("hu-HU")} {inv.currency}
                          </strong>
                        </div>
                      </div>
                      <label className="cursor-pointer inline-flex items-center gap-1.5 px-3 py-1.5 bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold rounded-lg">
                        <Upload className="w-3.5 h-3.5" /> Számlakép feltöltése
                        <input
                          type="file"
                          accept="image/*,.pdf"
                          className="hidden"
                          onChange={(e) => {
                            const f = e.target.files?.[0];
                            if (f) uploadForInvoice(inv.id, f);
                          }}
                        />
                      </label>
                    </div>
                  ))}
                </div>
              )}
            </section>

            {/* Bankkivonat és egyéb feltöltés */}
            <section className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-5 space-y-4">
              <div className="flex items-center gap-2">
                <Landmark className="w-5 h-5 text-indigo-600 dark:text-indigo-400" />
                <h2 className="font-bold text-slate-900 dark:text-white">
                  Bankkivonat / Egyéb bizonylat beküldése
                </h2>
              </div>
              <form onSubmit={handleGeneralUpload} className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <select
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                  className="px-3 py-2 border rounded-lg text-sm"
                >
                  <option value="bankkivonat">Bankkivonat (PDF/CSV)</option>
                  <option value="szamla_kep">Számlakép (automatikus párosítás)</option>
                  <option value="nyugta">Nyugta / Készpénzes bizonylat</option>
                  <option value="szerzodes">Szerződés / HR irat</option>
                  <option value="egyeb">Egyéb dokumentum</option>
                </select>

                {category === "bankkivonat" ? (
                  <select
                    value={bankSource}
                    onChange={(e) => setBankSource(e.target.value)}
                    className="px-3 py-2 border rounded-lg text-sm"
                  >
                    <option value="OTP">OTP Bank</option>
                    <option value="Wise">Wise</option>
                    <option value="Revolut">Revolut</option>
                    <option value="KH">K&amp;H Bank</option>
                    <option value="Erste">Erste Bank</option>
                    <option value="MBH">MBH Bank</option>
                    <option value="Egyéb">Egyéb</option>
                  </select>
                ) : (
                  <div className="text-xs text-slate-500 dark:text-slate-400 flex items-center px-2">
                    PDF, JPG, PNG, CSV támogatott
                  </div>
                )}

                <input
                  type="file"
                  required
                  onChange={(e) => setFile(e.target.files?.[0] || null)}
                  className="text-xs file:mr-2 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:bg-indigo-50 dark:file:bg-indigo-950 file:text-indigo-700 dark:file:text-indigo-300 file:font-semibold"
                />

                <div className="sm:col-span-3 flex justify-end">
                  <button
                    type="submit"
                    disabled={uploading || !file}
                    className="inline-flex items-center gap-2 px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-semibold rounded-lg disabled:opacity-50"
                  >
                    <Upload className="w-4 h-4" /> {uploading ? "Küldés..." : "Beküldés a könyvelőnek"}
                  </button>
                </div>
              </form>
            </section>

            {/* Beküldött bizonylatok */}
            <section className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-5">
              <h2 className="font-bold text-slate-900 dark:text-white mb-3 flex items-center gap-2">
                <FileText className="w-4 h-4 text-slate-500" /> Legutóbb feltöltött bizonylatok
              </h2>
              <div className="space-y-2">
                {data.recent_documents.map((d) => (
                  <div
                    key={d.id}
                    className="flex items-center justify-between text-sm py-2 border-b last:border-0 border-slate-100 dark:border-slate-800"
                  >
                    <span className="font-medium text-slate-800 dark:text-slate-200">
                      {d.original_filename}
                    </span>
                    <span className="text-xs text-slate-500 dark:text-slate-400">
                      {d.paired_invoice_number
                        ? `Párosítva: ${d.paired_invoice_number}`
                        : d.bank_source || d.category}
                    </span>
                  </div>
                ))}
                {data.recent_documents.length === 0 && (
                  <p className="text-xs text-slate-500 dark:text-slate-400">Még nincs feltöltött fájl.</p>
                )}
              </div>
            </section>
          </div>

          {/* Üzenőfal a könyvelővel */}
          <section className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 flex flex-col h-[560px]">
            <div className="p-4 border-b border-slate-200 dark:border-slate-800 font-bold text-slate-900 dark:text-white text-sm">
              Üzenetek a könyvelővel
            </div>
            <div className="flex-1 overflow-y-auto p-4 space-y-3 bg-slate-50 dark:bg-slate-950/50">
              {data.messages.map((m) => (
                <div
                  key={m.id}
                  className={`p-3 rounded-xl text-sm whitespace-pre-wrap ${
                    m.sender_role === "client"
                      ? "bg-indigo-600 text-white ml-6"
                      : "bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-100 mr-6"
                  }`}
                >
                  <p className="text-[11px] opacity-75 mb-1 font-medium">{m.sender_name}</p>
                  {m.body}
                </div>
              ))}
            </div>
            <form
              onSubmit={handleSendMessage}
              className="p-3 border-t border-slate-200 dark:border-slate-800 flex gap-2"
            >
              <input
                value={msgText}
                onChange={(e) => setMsgText(e.target.value)}
                placeholder="Üzenet a könyvelőnek..."
                className="flex-1 px-3 py-2 border rounded-lg text-sm"
              />
              <button
                type="submit"
                className="px-3 py-2 bg-indigo-600 text-white rounded-lg hover:bg-indigo-700"
              >
                <Send className="w-4 h-4" />
              </button>
            </form>
          </section>
        </div>
      </main>
    </div>
  );
}
