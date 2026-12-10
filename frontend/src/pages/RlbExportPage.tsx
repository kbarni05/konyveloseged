import React, { useEffect, useState } from "react";
import { Download, FileSpreadsheet, Package } from "lucide-react";
import { api } from "../api";
import { Client, Invoice } from "../types";

export default function RlbExportPage() {
  const [clients, setClients] = useState<Client[]>([]);
  const [clientId, setClientId] = useState<string>("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [direction, setDirection] = useState("BOTH");
  const [format, setFormat] = useState<"dbf_kettos" | "dbf_egyszeres" | "csv" | "zip_bundle">(
    "dbf_kettos"
  );
  const [csvEncoding, setCsvEncoding] = useState<"cp1250" | "utf-8-sig">("cp1250");
  const [onlyUnexported, setOnlyUnexported] = useState(false);
  const [markAsExported, setMarkAsExported] = useState(true);

  const [preview, setPreview] = useState<Invoice[]>([]);
  const [loadingPreview, setLoadingPreview] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [msg, setMsg] = useState("");

  useEffect(() => {
    api.listClients().then((cls) => {
      setClients(cls);
      if (cls.length > 0) {
        setClientId(String(cls[0].id));
        setFormat(cls[0].bookkeeping_type === "egyszeres" ? "dbf_egyszeres" : "dbf_kettos");
      }
    });
  }, []);

  const buildPayload = () => ({
    client_id: Number(clientId),
    date_from: dateFrom || null,
    date_to: dateTo || null,
    direction,
    format,
    only_unexported: onlyUnexported,
    mark_as_exported: markAsExported,
    csv_encoding: csvEncoding,
  });

  const refreshPreview = async () => {
    if (!clientId) return;
    setLoadingPreview(true);
    setMsg("");
    try {
      const rows = await api.previewRlb(buildPayload());
      setPreview(rows);
    } finally {
      setLoadingPreview(false);
    }
  };

  useEffect(() => {
    if (clientId) refreshPreview();
  }, [clientId, dateFrom, dateTo, direction, onlyUnexported]);

  const handleExport = async () => {
    if (!clientId) return;
    setExporting(true);
    setMsg("");
    try {
      await api.exportRlb(buildPayload());
      setMsg("RLB-60 export sikeresen legenerálva és letöltve!");
      refreshPreview();
    } catch (err: unknown) {
      setMsg(err instanceof Error ? err.message : "Export hiba");
    } finally {
      setExporting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-slate-900">RLB-60 Könyvelőprogram Export</h2>
        <p className="text-sm text-slate-500">
          Közvetlen RLB-60 DBF (<code>KSZLAKET.DBF</code> / <code>KSZAMLAK.DBF</code>, Windows-1250), RLB CSV Import, vagy teljes ZIP csomag számlaképekkel.
        </p>
      </div>

      <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Ügyfél</label>
            <select
              value={clientId}
              onChange={(e) => {
                setClientId(e.target.value);
                const c = clients.find((x) => String(x.id) === e.target.value);
                if (c) setFormat(c.bookkeeping_type === "egyszeres" ? "dbf_egyszeres" : "dbf_kettos");
              }}
              className="w-full px-3 py-2 border rounded-lg text-sm"
            >
              {clients.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.bookkeeping_type === "kettos" ? "Kettős" : "Egyszeres"})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Export formátum</label>
            <select
              value={format}
              onChange={(e) => setFormat(e.target.value as typeof format)}
              className="w-full px-3 py-2 border rounded-lg text-sm"
            >
              <option value="dbf_kettos">RLB Kettős DBF (KSZLAKET.DBF)</option>
              <option value="dbf_egyszeres">RLB Egyszeres DBF (KSZAMLAK.DBF)</option>
              <option value="csv">RLB CSV Import (;-tagolt)</option>
              <option value="zip_bundle">Teljes ZIP csomag (DBF + CSV + Számlaképek)</option>
            </select>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Dátumtól</label>
            <input
              type="date"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              className="w-full px-3 py-2 border rounded-lg text-sm"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Dátumig</label>
            <input
              type="date"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              className="w-full px-3 py-2 border rounded-lg text-sm"
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-4 pt-2 border-t border-slate-100">
          <div className="flex flex-wrap items-center gap-4 text-sm">
            <select
              value={direction}
              onChange={(e) => setDirection(e.target.value)}
              className="px-3 py-1.5 border rounded-lg text-sm"
            >
              <option value="BOTH">Kimenő + Bejövő</option>
              <option value="OUTBOUND">Csak kimenő (vevői)</option>
              <option value="INBOUND">Csak bejövő (szállítói)</option>
            </select>

            {(format === "csv" || format === "zip_bundle") && (
              <select
                value={csvEncoding}
                onChange={(e) => setCsvEncoding(e.target.value as "cp1250" | "utf-8-sig")}
                className="px-3 py-1.5 border rounded-lg text-sm"
              >
                <option value="cp1250">Kódolás: Windows-1250 (RLB alapért.)</option>
                <option value="utf-8-sig">Kódolás: UTF-8 BOM (Excel)</option>
              </select>
            )}

            <label className="inline-flex items-center gap-2 text-slate-700">
              <input
                type="checkbox"
                checked={onlyUnexported}
                onChange={(e) => setOnlyUnexported(e.target.checked)}
              />
              Csak még nem exportáltak
            </label>

            <label className="inline-flex items-center gap-2 text-slate-700">
              <input
                type="checkbox"
                checked={markAsExported}
                onChange={(e) => setMarkAsExported(e.target.checked)}
              />
              Exportáltként megjelölés
            </label>
          </div>

          <button
            onClick={handleExport}
            disabled={exporting || preview.length === 0}
            className="inline-flex items-center gap-2 px-5 py-2.5 bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-semibold rounded-lg disabled:opacity-50"
          >
            {format === "zip_bundle" ? (
              <Package className="w-4 h-4" />
            ) : format === "csv" ? (
              <FileSpreadsheet className="w-4 h-4" />
            ) : (
              <Download className="w-4 h-4" />
            )}
            {exporting ? "Generálás..." : `RLB Export letöltése (${preview.length} db)`}
          </button>
        </div>

        {msg && (
          <div className="p-3 rounded-lg bg-emerald-50 text-emerald-800 text-sm border border-emerald-200">
            {msg}
          </div>
        )}
      </div>

      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
        <div className="px-5 py-3 border-b bg-slate-50 flex items-center justify-between">
          <span className="text-sm font-semibold text-slate-800">
            Export előnézet ({preview.length} tétel)
          </span>
          {loadingPreview && <span className="text-xs text-slate-500">Frissítés...</span>}
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50 text-slate-600 text-xs uppercase">
              <tr>
                <th className="px-4 py-2.5">Számlaszám</th>
                <th className="px-4 py-2.5">Irány</th>
                <th className="px-4 py-2.5">Kelt</th>
                <th className="px-4 py-2.5">Partner</th>
                <th className="px-4 py-2.5">ÁFA</th>
                <th className="px-4 py-2.5 text-right">Nettó</th>
                <th className="px-4 py-2.5 text-right">Bruttó</th>
                <th className="px-4 py-2.5">Státusz</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {preview.map((inv) => (
                <tr key={inv.id}>
                  <td className="px-4 py-2.5 font-mono font-medium">{inv.invoice_number}</td>
                  <td className="px-4 py-2.5 text-xs">
                    {inv.direction === "OUTBOUND" ? "Vevő (V)" : "Szállító (S)"}
                  </td>
                  <td className="px-4 py-2.5 text-xs">{inv.issue_date}</td>
                  <td className="px-4 py-2.5">{inv.partner_name}</td>
                  <td className="px-4 py-2.5 text-xs">{inv.vat_rate}</td>
                  <td className="px-4 py-2.5 text-right">
                    {Number(inv.net_amount).toLocaleString("hu-HU")} {inv.currency}
                  </td>
                  <td className="px-4 py-2.5 text-right font-semibold">
                    {Number(inv.gross_amount).toLocaleString("hu-HU")} {inv.currency}
                  </td>
                  <td className="px-4 py-2.5 text-xs">
                    {inv.exported_to_rlb ? (
                      <span className="text-emerald-700 font-medium">Korábban exportálva</span>
                    ) : (
                      <span className="text-indigo-600 font-medium">Új tétel</span>
                    )}
                  </td>
                </tr>
              ))}
              {preview.length === 0 && (
                <tr>
                  <td colSpan={8} className="p-8 text-center text-slate-500">
                    Nincs a szűrésnek megfelelő exportálható számla.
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
