import React, { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  AlertTriangle,
  ArrowDownLeft,
  ArrowUpRight,
  Code2,
  FileCheck2,
  Link2,
  Search,
  Upload,
} from "lucide-react";
import { api } from "../api";
import { Client, DocumentItem, Invoice } from "../types";

export default function InvoicesPage() {
  const [searchParams] = useSearchParams();
  const [clients, setClients] = useState<Client[]>([]);
  const [invoices, setInvoices] = useState<Invoice[]>([]);
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [loading, setLoading] = useState(true);

  const [clientId, setClientId] = useState("");
  const [direction, setDirection] = useState("");
  const [missingOnly, setMissingOnly] = useState(searchParams.get("missing") === "true");
  const [search, setSearch] = useState("");

  const load = async () => {
    setLoading(true);
    try {
      const [cls, invs, dcs] = await Promise.all([
        api.listClients(),
        api.listInvoices({
          client_id: clientId,
          direction,
          missing_doc: missingOnly ? "true" : "",
          search,
        }),
        api.listDocuments(clientId ? Number(clientId) : undefined),
      ]);
      setClients(cls);
      setInvoices(invs);
      setDocs(dcs);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [clientId, direction, missingOnly]);

  const handleQuickUpload = async (inv: Invoice, file: File) => {
    const fd = new FormData();
    fd.append("client_id", String(inv.client_id));
    fd.append("category", "szamla_kep");
    fd.append("invoice_id", String(inv.id));
    fd.append("file", file);
    await api.uploadDocument(fd);
    load();
  };

  const handlePairSelect = async (inv: Invoice, docIdStr: string) => {
    await api.pairInvoice(inv.id, docIdStr ? Number(docIdStr) : null);
    load();
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-slate-900">Számlák (NAV 3.0)</h2>
        <p className="text-sm text-slate-500">
          Szinkronizált kimenő és bejövő számlák, számlakép-párosítás és NAV XML megtekintés.
        </p>
      </div>

      <div className="bg-white p-4 rounded-xl border border-slate-200 flex flex-wrap gap-3 items-center">
        <select
          value={clientId}
          onChange={(e) => setClientId(e.target.value)}
          className="px-3 py-2 border rounded-lg text-sm"
        >
          <option value="">Összes ügyfél</option>
          {clients.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>

        <select
          value={direction}
          onChange={(e) => setDirection(e.target.value)}
          className="px-3 py-2 border rounded-lg text-sm"
        >
          <option value="">Mindkét irány</option>
          <option value="OUTBOUND">Kimenő (vevő)</option>
          <option value="INBOUND">Bejövő (szállító)</option>
        </select>

        <label className="inline-flex items-center gap-2 text-sm text-slate-700 px-2">
          <input
            type="checkbox"
            checked={missingOnly}
            onChange={(e) => setMissingOnly(e.target.checked)}
            className="rounded text-indigo-600"
          />
          Csak hiányzó számlaképek
        </label>

        <div className="flex-1 min-w-[200px] flex gap-2">
          <div className="relative flex-1">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && load()}
              placeholder="Keresés számlaszámra, partnerre, adószámra..."
              className="w-full pl-9 pr-3 py-2 border rounded-lg text-sm"
            />
          </div>
          <button
            onClick={load}
            className="px-4 py-2 bg-slate-900 text-white text-sm font-medium rounded-lg hover:bg-slate-800"
          >
            Szűrés
          </button>
        </div>
      </div>

      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
        {loading ? (
          <div className="p-8 text-center text-slate-500">Betöltés...</div>
        ) : invoices.length === 0 ? (
          <div className="p-8 text-center text-slate-500 text-sm">
            Nincs a szűrésnek megfelelő számla.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-slate-50 text-slate-600 text-xs uppercase">
                <tr>
                  <th className="px-4 py-3">Irány</th>
                  <th className="px-4 py-3">Számlaszám</th>
                  <th className="px-4 py-3">Ügyfél / Partner</th>
                  <th className="px-4 py-3">Kelt / Telj.</th>
                  <th className="px-4 py-3 text-right">Nettó / Bruttó</th>
                  <th className="px-4 py-3">Számlakép párosítás</th>
                  <th className="px-4 py-3">RLB</th>
                  <th className="px-4 py-3">XML</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {invoices.map((inv) => {
                  const clientDocs = docs.filter((d) => d.client_id === inv.client_id);
                  return (
                    <tr key={inv.id} className="hover:bg-slate-50">
                      <td className="px-4 py-3">
                        {inv.direction === "OUTBOUND" ? (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium bg-indigo-50 text-indigo-700">
                            <ArrowUpRight className="w-3 h-3" /> Kimenő
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium bg-slate-100 text-slate-700">
                            <ArrowDownLeft className="w-3 h-3" /> Bejövő
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <div className="font-mono font-semibold text-slate-900">
                          {inv.invoice_number}
                        </div>
                        <div className="text-xs text-slate-400">ÁFA: {inv.vat_rate}%</div>
                      </td>
                      <td className="px-4 py-3">
                        <div className="font-medium text-slate-900">{inv.partner_name}</div>
                        <div className="text-xs text-slate-500">
                          {inv.client_name} • {inv.partner_tax_number || inv.partner_eu_vat || "-"}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-600">
                        <div>{inv.issue_date}</div>
                        <div className="text-slate-400">{inv.delivery_date || "-"}</div>
                      </td>
                      <td className="px-4 py-3 text-right">
                        <div className="font-semibold text-slate-900">
                          {Number(inv.gross_amount).toLocaleString("hu-HU")} {inv.currency}
                        </div>
                        <div className="text-xs text-slate-400">
                          Nettó: {Number(inv.net_amount).toLocaleString("hu-HU")}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-2">
                          {inv.document_id ? (
                            <button
                              onClick={() =>
                                api.downloadProtected(
                                  `/api/documents/${inv.document_id}/download`,
                                  inv.document_filename || "szamla.pdf"
                                )
                              }
                              className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700 bg-emerald-50 px-2 py-1 rounded-lg hover:bg-emerald-100"
                            >
                              <FileCheck2 className="w-3.5 h-3.5" />
                              <span className="max-w-[120px] truncate">{inv.document_filename}</span>
                            </button>
                          ) : (
                            <label className="cursor-pointer inline-flex items-center gap-1 text-xs font-medium text-amber-700 bg-amber-50 border border-amber-200 px-2 py-1 rounded-lg hover:bg-amber-100">
                              <Upload className="w-3.5 h-3.5" /> Feltöltés
                              <input
                                type="file"
                                className="hidden"
                                onChange={(e) => {
                                  const f = e.target.files?.[0];
                                  if (f) handleQuickUpload(inv, f);
                                }}
                              />
                            </label>
                          )}

                          {clientDocs.length > 0 && (
                            <select
                              title="Párosítás meglévő bizonylathoz"
                              value={inv.document_id || ""}
                              onChange={(e) => handlePairSelect(inv, e.target.value)}
                              className="text-xs border rounded px-1.5 py-1 max-w-[110px]"
                            >
                              <option value="">-- Nincs --</option>
                              {clientDocs.map((d) => (
                                <option key={d.id} value={d.id}>
                                  {d.original_filename}
                                </option>
                              ))}
                            </select>
                          )}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        {inv.exported_to_rlb ? (
                          <span className="text-xs font-medium text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded-full">
                            Exportálva
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 text-xs text-slate-500">
                            <Link2 className="w-3 h-3" /> Várakozik
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <button
                          onClick={() =>
                            api.downloadProtected(
                              `/api/invoices/${inv.id}/xml`,
                              `${inv.invoice_number}.xml`
                            )
                          }
                          title="NAV 3.0 XML letöltése"
                          className="p-1.5 text-slate-500 hover:text-indigo-600 hover:bg-slate-100 rounded"
                        >
                          <Code2 className="w-4 h-4" />
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
