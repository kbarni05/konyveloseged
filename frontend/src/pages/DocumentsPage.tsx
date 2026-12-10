import React, { useEffect, useState } from "react";
import { Download, FileCheck2, Trash2, Upload } from "lucide-react";
import { api } from "../api";
import { Client, DocumentItem } from "../types";

const CATEGORY_LABELS: Record<string, string> = {
  szamla_kep: "Számlakép (PDF/fotó)",
  bankkivonat: "Bankkivonat",
  nyugta: "Nyugta / Készpénzes bizonylat",
  szerzodes: "Szerződés / HR irat",
  egyeb: "Egyéb bizonylat",
};

export default function DocumentsPage() {
  const [clients, setClients] = useState<Client[]>([]);
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [selectedClient, setSelectedClient] = useState<string>("");
  const [category, setCategory] = useState("szamla_kep");
  const [bankSource, setBankSource] = useState("");
  const [notes, setNotes] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [statusMsg, setStatusMsg] = useState("");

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

  const handleDelete = async (id: number) => {
    if (!confirm("Biztosan törlöd a bizonylatot?")) return;
    await api.deleteDocument(id);
    load();
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-slate-900">Bizonylatok és Bankkivonatok</h2>
        <p className="text-sm text-slate-500">
          Számlaképek automatikus NAV-párosítással, valamint OTP, Wise, Revolut és egyéb bankkivonatok kezelése.
        </p>
      </div>

      <form
        onSubmit={handleUpload}
        className="bg-white rounded-xl border border-slate-200 p-5 space-y-4"
      >
        <h3 className="font-semibold text-slate-900">Új bizonylat feltöltése</h3>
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
            className="text-sm file:mr-3 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:bg-indigo-50 file:text-indigo-700 file:font-semibold"
          />
        </div>

        <div className="flex items-center justify-between">
          <p className="text-xs text-slate-500">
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
          <div className="p-3 rounded-lg bg-emerald-50 text-emerald-800 text-sm border border-emerald-200">
            {statusMsg}
          </div>
        )}
      </form>

      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50 text-slate-600 text-xs uppercase">
              <tr>
                <th className="px-5 py-3">Fájlnév</th>
                <th className="px-5 py-3">Kategória</th>
                <th className="px-5 py-3">Feltöltő</th>
                <th className="px-5 py-3">Párosított NAV számla</th>
                <th className="px-5 py-3">Méret</th>
                <th className="px-5 py-3 text-right">Műveletek</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {docs.map((d) => (
                <tr key={d.id} className="hover:bg-slate-50">
                  <td className="px-5 py-3 font-medium text-slate-900">{d.original_filename}</td>
                  <td className="px-5 py-3">
                    <span className="px-2 py-0.5 rounded-full text-xs bg-slate-100 text-slate-700 font-medium">
                      {CATEGORY_LABELS[d.category] || d.category}
                      {d.bank_source ? ` (${d.bank_source})` : ""}
                    </span>
                  </td>
                  <td className="px-5 py-3 text-xs text-slate-500">
                    {d.uploaded_by === "client" ? "Ügyfél (Portál)" : "Könyvelő"}
                  </td>
                  <td className="px-5 py-3">
                    {d.paired_invoice_number ? (
                      <span className="inline-flex items-center gap-1 text-xs font-mono font-medium text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded-full">
                        <FileCheck2 className="w-3 h-3" /> {d.paired_invoice_number}
                      </span>
                    ) : (
                      <span className="text-xs text-slate-400">Nincs párosítva</span>
                    )}
                  </td>
                  <td className="px-5 py-3 text-xs text-slate-500">
                    {(d.file_size / 1024).toFixed(1)} KB
                  </td>
                  <td className="px-5 py-3 text-right space-x-1">
                    <button
                      onClick={() =>
                        api.downloadProtected(`/api/documents/${d.id}/download`, d.original_filename)
                      }
                      className="p-1.5 text-slate-500 hover:text-indigo-600 rounded"
                      title="Letöltés"
                    >
                      <Download className="w-4 h-4" />
                    </button>
                    <button
                      onClick={() => handleDelete(d.id)}
                      className="p-1.5 text-slate-400 hover:text-red-600 rounded"
                      title="Törlés"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </td>
                </tr>
              ))}
              {docs.length === 0 && (
                <tr>
                  <td colSpan={6} className="p-8 text-center text-slate-500">
                    Még nincs feltöltött bizonylat.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
