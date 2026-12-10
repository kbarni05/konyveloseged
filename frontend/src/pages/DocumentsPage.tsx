import React, { useEffect, useState } from "react";
import { Download, FileCheck2, FileSpreadsheet, Landmark, Trash2, Undo2, Upload, X } from "lucide-react";
import { api } from "../api";
import { Client, DocumentItem } from "../types";
import PublishDialog from "../components/PublishDialog";

const CATEGORY_LABELS: Record<string, string> = {
  szamla_kep: "Számlakép (PDF/fotó)",
  bankkivonat: "Bankkivonat",
  nyugta: "Nyugta / Készpénzes bizonylat",
  szerzodes: "Szerződés / HR irat",
  egyeb: "Egyéb bizonylat",
};

interface ParsedBankResult {
  docId: number;
  warning?: string | null;
  filename: string;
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
}

export default function DocumentsPage() {
  const [clients, setClients] = useState<Client[]>([]);
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [selectedClient, setSelectedClient] = useState<string>("");
  const [category, setCategory] = useState("szamla_kep");
  const [bankSource, setBankSource] = useState("");
  const [notes, setNotes] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [publishDoc, setPublishDoc] = useState<DocumentItem | null>(null);
  const [publishInfo, setPublishInfo] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [statusMsg, setStatusMsg] = useState("");
  const [bankPreview, setBankPreview] = useState<ParsedBankResult | null>(null);

  const handleUnpublish = async (id: number) => {
    if (!window.confirm("Visszavonod a jóváhagyást? A NAS-ra másolt fájl törlődik.")) return;
    await api.unpublishDocument(id);
    await load();
  };

  const load = async () => {
    const [cls, dcs] = await Promise.all([
      api.listClients(),
      api.listDocuments(selectedClient ? Number(selectedClient) : undefined),
    ]);
    setClients(cls);
    setDocs(dcs);
    if (!selectedClient && cls.length > 0) {
      setSelectedClient(String(cls[0].id));
    }
  };

  useEffect(() => {
    load();
  }, [selectedClient]);

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file || !selectedClient) return;
    setUploading(true);
    setStatusMsg("");
    try {
      const fd = new FormData();
      fd.append("client_id", selectedClient);
      fd.append("category", category);
      if (category === "bankkivonat" && bankSource) fd.append("bank_source", bankSource);
      if (notes) fd.append("notes", notes);
      fd.append("file", file);
      const created = await api.uploadDocument(fd);
      setStatusMsg(
        created.paired_invoice_number
          ? `Feltöltve és automatikusan párosítva a(z) ${created.paired_invoice_number} számlához!`
          : "Bizonylat sikeresen feltöltve."
      );
      setFile(null);
      setNotes("");
      load();
    } finally {
      setUploading(false);
    }
  };

  const handleParseBank = async (doc: DocumentItem) => {
    const res = await api.parseBankDocument(doc.id);
    setBankPreview({ docId: doc.id, filename: doc.original_filename, ...res });
  };

  const handleDelete = async (id: number) => {
    if (!confirm("Biztosan törlöd a bizonylatot?")) return;
    await api.deleteDocument(id);
    load();
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-slate-900 dark:text-white">
          Bizonylatok és Bankkivonat feldolgozó
        </h2>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Számlaképek automatikus NAV-párosítással, valamint OTP, Wise, Revolut PDF/CSV bankkivonatok RLB konverziója.
        </p>
      </div>

      <form
        onSubmit={handleUpload}
        className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-5 space-y-4"
      >
        <h3 className="font-semibold text-slate-900 dark:text-white">Új bizonylat feltöltése</h3>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          <select
            required
            value={selectedClient}
            onChange={(e) => setSelectedClient(e.target.value)}
            className="px-3 py-2 border rounded-lg text-sm"
          >
            <option value="">Válassz ügyfelet...</option>
            {clients.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>

          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="px-3 py-2 border rounded-lg text-sm"
          >
            {Object.entries(CATEGORY_LABELS).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>

          {category === "bankkivonat" ? (
            <select
              value={bankSource}
              onChange={(e) => setBankSource(e.target.value)}
              className="px-3 py-2 border rounded-lg text-sm"
            >
              <option value="">Bank kiválasztása...</option>
              <option value="OTP">OTP Bank</option>
              <option value="Wise">Wise</option>
              <option value="Revolut">Revolut</option>
              <option value="KH">K&amp;H Bank</option>
              <option value="Erste">Erste Bank</option>
              <option value="MBH">MBH Bank</option>
              <option value="Egyéb">Egyéb</option>
            </select>
          ) : (
            <input
              placeholder="Megjegyzés (opcionális)"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              className="px-3 py-2 border rounded-lg text-sm"
            />
          )}

          <input
            type="file"
            required
            onChange={(e) => setFile(e.target.files?.[0] || null)}
            className="text-sm file:mr-3 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:bg-indigo-50 dark:file:bg-indigo-950 file:text-indigo-700 dark:file:text-indigo-300 file:font-semibold"
          />
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Tipp: Ha a fájlnév vagy a PDF tartalmazza a számlaszámot (pl. <code>KSZ-2026-00101.pdf</code>), a rendszer automatikusan párosítja!
          </p>
          <button
            type="submit"
            disabled={uploading || !file}
            className="inline-flex items-center gap-2 px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-semibold rounded-lg disabled:opacity-50"
          >
            <Upload className="w-4 h-4" /> {uploading ? "Feltöltés..." : "Feltöltés"}
          </button>
        </div>

        {statusMsg && (
          <div className="p-3 rounded-lg bg-emerald-50 dark:bg-emerald-950/50 text-emerald-800 dark:text-emerald-200 text-sm border border-emerald-200 dark:border-emerald-800">
            {statusMsg}
          </div>
        )}
      </form>

      <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50 dark:bg-slate-800/80 text-slate-600 dark:text-slate-300 text-xs uppercase">
              <tr>
                <th className="px-5 py-3">Fájlnév</th>
                <th className="px-5 py-3">Kategória</th>
                <th className="px-5 py-3">Feltöltő</th>
                <th className="px-5 py-3">Párosított NAV számla</th>
                <th className="px-5 py-3">Méret</th>
                <th className="px-5 py-3 text-right">Műveletek</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {docs.map((d) => (
                <tr key={d.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                  <td className="px-5 py-3 font-medium text-slate-900 dark:text-white">
                    {d.original_filename}
                  </td>
                  <td className="px-5 py-3">
                    <span className="px-2 py-0.5 rounded-full text-xs bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 font-medium">
                      {CATEGORY_LABELS[d.category] || d.category}
                      {d.bank_source ? ` (${d.bank_source})` : ""}
                    </span>
                  </td>
                  <td className="px-5 py-3 text-xs text-slate-500 dark:text-slate-400">
                    {d.uploaded_by === "client" ? "Ügyfél (Portál)" : "Könyvelő"}
                  </td>
                  <td className="px-5 py-3">
                    {d.paired_invoice_number ? (
                      <span className="inline-flex items-center gap-1 text-xs font-mono font-medium text-emerald-700 dark:text-emerald-300 bg-emerald-50 dark:bg-emerald-950/60 px-2 py-0.5 rounded-full">
                        <FileCheck2 className="w-3 h-3" /> {d.paired_invoice_number}
                      </span>
                    ) : (
                      <span className="text-xs text-slate-400">Nincs párosítva</span>
                    )}
                  </td>
                  <td className="px-5 py-3 text-xs text-slate-500 dark:text-slate-400">
                    {(d.file_size / 1024).toFixed(1)} KB
                  </td>
                  <td className="px-5 py-3 text-right space-x-1">
                    {d.category === "bankkivonat" && (
                      <button
                        onClick={() => handleParseBank(d)}
                        className="inline-flex items-center gap-1 px-2 py-1 text-xs font-semibold text-indigo-700 dark:text-indigo-300 bg-indigo-50 dark:bg-indigo-950/60 hover:bg-indigo-100 rounded-lg"
                        title="Bankkivonat feldolgozása és RLB CSV konverzió"
                      >
                        <Landmark className="w-3.5 h-3.5" /> Feldolgozás
                      </button>
                    )}
                    {(
                      <button
                        onClick={() => setPublishDoc(d)}
                        className="p-1.5 text-slate-500 hover:text-emerald-600 rounded"
                        title="Jóváhagyás és áthelyezés az RLB mappába"
                      >
                        <FileCheck2 className="w-4 h-4" />
                      </button>
                    )}
                    <button
                      onClick={() =>
                        api.downloadProtected(`/api/documents/${d.id}/download`, d.original_filename)
                      }
                      className="p-1.5 text-slate-500 hover:text-indigo-600 rounded"
                      title="Letöltés"
                    >
                      <Download className="w-4 h-4" />
                    </button>
                    {(d.notes || "").includes("RLB: ") && (
                      <button
                        onClick={() => handleUnpublish(d.id)}
                        className="p-1.5 text-slate-500 hover:text-amber-600 rounded"
                        title="Jóváhagyás visszavonása (a NAS-on lévő másolat törlése)"
                      >
                        <Undo2 className="w-4 h-4" />
                      </button>
                    )}
                    <button
                      onClick={() => handleDelete(d.id)}
                      className="p-1.5 text-slate-400 hover:text-red-500 rounded"
                      title="Törlés"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </td>
                </tr>
              ))}
              {docs.length === 0 && (
                <tr>
                  <td colSpan={6} className="p-8 text-center text-slate-500 dark:text-slate-400">
                    Még nincs feltöltött bizonylat.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Bankkivonat feldolgozó & RLB konverter modal */}
      {bankPreview && (
        <div className="fixed inset-0 bg-black/60 z-50 flex items-center justify-center p-4">
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl max-w-4xl w-full max-h-[85vh] flex flex-col overflow-hidden">
            <div className="p-5 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
              <div>
                <h3 className="font-bold text-lg text-slate-900 dark:text-white">
                  Bankkivonat elemzés: {bankPreview.filename}
                </h3>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Felismert bank: <strong>{bankPreview.detected_bank}</strong> ({bankPreview.format}) •{" "}
                  {bankPreview.warning && (
                    <div className="mt-2 rounded bg-amber-100 px-2 py-1 text-amber-800">
                      {bankPreview.warning}
                    </div>
                  )}
                  {bankPreview.transaction_count} tétel
                </p>
              </div>
              <button onClick={() => setBankPreview(null)}>
                <X className="w-5 h-5 text-slate-400" />
              </button>
            </div>

            <div className="p-5 space-y-4 overflow-y-auto">
              <div className="grid grid-cols-3 gap-3 text-center">
                <div className="p-3 rounded-xl bg-emerald-50 dark:bg-emerald-950/50 border border-emerald-200 dark:border-emerald-800">
                  <p className="text-xs text-emerald-700 dark:text-emerald-300">Jóváírások</p>
                  <p className="text-lg font-bold text-emerald-800 dark:text-emerald-200">
                    +{Number(bankPreview.total_credit).toLocaleString("hu-HU")}
                  </p>
                </div>
                <div className="p-3 rounded-xl bg-red-50 dark:bg-red-950/50 border border-red-200 dark:border-red-800">
                  <p className="text-xs text-red-700 dark:text-red-300">Terhelések</p>
                  <p className="text-lg font-bold text-red-800 dark:text-red-200">
                    -{Number(bankPreview.total_debit).toLocaleString("hu-HU")}
                  </p>
                </div>
                <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700">
                  <p className="text-xs text-slate-500 dark:text-slate-400">Nettó változás</p>
                  <p className="text-lg font-bold text-slate-900 dark:text-white">
                    {Number(bankPreview.net_change).toLocaleString("hu-HU")}
                  </p>
                </div>
              </div>

              <div className="overflow-x-auto border border-slate-200 dark:border-slate-800 rounded-xl">
                <table className="w-full text-xs text-left">
                  <thead className="bg-slate-50 dark:bg-slate-800 text-slate-600 dark:text-slate-300 uppercase">
                    <tr>
                      <th className="px-3 py-2">Dátum</th>
                      <th className="px-3 py-2">Irány</th>
                      <th className="px-3 py-2">Partner</th>
                      <th className="px-3 py-2">Közlemény</th>
                      <th className="px-3 py-2 text-right">Összeg</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                    {bankPreview.transactions.slice(0, 50).map((tx, idx) => (
                      <tr key={idx}>
                        <td className="px-3 py-2 font-mono">{tx.booking_date}</td>
                        <td className="px-3 py-2">
                          <span
                            className={`px-1.5 py-0.5 rounded font-semibold ${
                              tx.direction === "J"
                                ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300"
                                : "bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300"
                            }`}
                          >
                            {tx.direction === "J" ? "Jóváírás" : "Terhelés"}
                          </span>
                        </td>
                        <td className="px-3 py-2 font-medium">{tx.partner}</td>
                        <td className="px-3 py-2 text-slate-500 dark:text-slate-400 max-w-[260px] truncate">
                          {tx.description}
                        </td>
                        <td className="px-3 py-2 text-right font-mono font-semibold">
                          {Number(tx.amount).toLocaleString("hu-HU")} {tx.currency}
                        </td>
                      </tr>
                    ))}
                    {bankPreview.transactions.length === 0 && (
                      <tr>
                        <td colSpan={5} className="p-6 text-center text-slate-500">
                          Nem sikerült tételt felismerni ebből a fájlból (próbáld CSV formátumban).
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="p-4 border-t border-slate-200 dark:border-slate-800 flex justify-end gap-2">
              <button
                onClick={() => api.exportBankRlbCsv(bankPreview.docId, "cp1250")}
                className="inline-flex items-center gap-2 px-4 py-2 bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-semibold rounded-lg"
              >
                <FileSpreadsheet className="w-4 h-4" /> Letöltés RLB Bank CSV-ként (cp1250)
              </button>
            </div>
          </div>
        </div>
      )}

      {publishDoc && (
        <PublishDialog
          documentId={publishDoc.id}
          filename={publishDoc.original_filename}
          clients={clients}
          onClose={() => setPublishDoc(null)}
          onDone={(path) => {
            setPublishDoc(null);
            setPublishInfo(`Áthelyezve: ${path}`);
            load();
          }}
        />
      )}
      {publishInfo && (
        <div className="fixed bottom-4 right-4 z-50 rounded-lg bg-emerald-600 px-4 py-2 text-sm text-white shadow-lg">
          {publishInfo}
        </div>
      )}
    </div>
  );
}
