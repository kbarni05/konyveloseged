import React, { useEffect, useState } from "react";
import {
  CheckCircle2,
  Database,
  Download,
  FileSearch,
  FileSpreadsheet,
  HardDrive,
  Package,
  RefreshCw,
  Upload,
} from "lucide-react";
import { api } from "../api";
import { Client, Invoice } from "../types";

interface DbfInspectionResult {
  filename: string;
  dbf_version: string;
  codepage_byte: string;
  encoding: string;
  record_count: number;
  header_len: number;
  record_len: number;
  fields: {
    name: string;
    type: string;
    length: number;
    decimals: number;
    matches_kettos: boolean;
    matches_egyszeres: boolean;
  }[];
  diff_vs_kettos: {
    missing_in_file: string[];
    extra_in_file: string[];
  };
  sample_rows: Record<string, unknown>[];
}

export default function RlbExportPage() {
  const [activeTab, setActiveTab] = useState<"export" | "import">("import");
  const [clients, setClients] = useState<Client[]>([]);
  const [clientId, setClientId] = useState<string>("");

  // Export state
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

  // Import & NAS state
  const [nasInfo, setNasInfo] = useState<{
    nas_dir: string;
    available: boolean;
    files: { relative_path: string; filename: string; size_bytes: number; modified_at: string }[];
  } | null>(null);
  const [selectedNasFile, setSelectedNasFile] = useState("");
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [importDirection, setImportDirection] = useState<"OUTBOUND" | "INBOUND">("OUTBOUND");
  const [markAsBooked, setMarkAsBooked] = useState(true);
  const [inspection, setInspection] = useState<DbfInspectionResult | null>(null);
  const [busyImport, setBusyImport] = useState(false);

  const [msg, setMsg] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const loadNas = () => {
    api.getRlbNasFiles().then((res) => {
      setNasInfo(res);
      if (res.files.length > 0 && !selectedNasFile) {
        setSelectedNasFile(res.files[0].relative_path);
      }
    });
  };

  useEffect(() => {
    api.listClients().then((cls) => {
      setClients(cls);
      if (cls.length > 0) {
        setClientId(String(cls[0].id));
        setFormat(cls[0].bookkeeping_type === "egyszeres" ? "dbf_egyszeres" : "dbf_kettos");
      }
    });
    loadNas();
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
    try {
      const rows = await api.previewRlb(buildPayload());
      setPreview(rows);
    } finally {
      setLoadingPreview(false);
    }
  };

  useEffect(() => {
    if (clientId && activeTab === "export") refreshPreview();
  }, [clientId, dateFrom, dateTo, direction, onlyUnexported, activeTab]);

  const handleExport = async () => {
    if (!clientId) return;
    setExporting(true);
    setMsg(null);
    try {
      await api.exportRlb(buildPayload());
      setMsg({ type: "ok", text: "RLB-60 export sikeresen legenerálva és letöltve!" });
      refreshPreview();
    } catch (err: unknown) {
      setMsg({ type: "err", text: err instanceof Error ? err.message : "Export hiba" });
    } finally {
      setExporting(false);
    }
  };

  const handleInspectUpload = async () => {
    if (!uploadFile) return;
    setBusyImport(true);
    setMsg(null);
    try {
      const fd = new FormData();
      fd.append("file", uploadFile);
      const res = (await api.inspectRlbUpload(fd)) as unknown as DbfInspectionResult;
      setInspection(res);
    } catch (err: unknown) {
      setMsg({ type: "err", text: err instanceof Error ? err.message : "DBF elemzési hiba" });
    } finally {
      setBusyImport(false);
    }
  };

  const handleImportUpload = async () => {
    if (!uploadFile || !clientId) return;
    setBusyImport(true);
    setMsg(null);
    try {
      const fd = new FormData();
      fd.append("client_id", clientId);
      fd.append("default_direction", importDirection);
      fd.append("mark_as_booked", String(markAsBooked));
      fd.append("file", uploadFile);
      const res = await api.importRlbUpload(fd);
      setMsg({ type: "ok", text: res.message });
    } catch (err: unknown) {
      setMsg({ type: "err", text: err instanceof Error ? err.message : "Import hiba" });
    } finally {
      setBusyImport(false);
    }
  };

  const handleInspectNas = async (relPath: string) => {
    setBusyImport(true);
    setMsg(null);
    try {
      const res = (await api.inspectRlbNas(relPath)) as unknown as DbfInspectionResult;
      setInspection(res);
    } catch (err: unknown) {
      setMsg({ type: "err", text: err instanceof Error ? err.message : "NAS DBF elemzési hiba" });
    } finally {
      setBusyImport(false);
    }
  };

  const handleImportNas = async (relPath: string) => {
    if (!clientId) return;
    setBusyImport(true);
    setMsg(null);
    try {
      const res = await api.importRlbNas({
        client_id: Number(clientId),
        relative_path: relPath,
        default_direction: importDirection,
        mark_as_booked: markAsBooked,
      });
      setMsg({ type: "ok", text: res.message });
    } catch (err: unknown) {
      setMsg({ type: "err", text: err instanceof Error ? err.message : "NAS import hiba" });
    } finally {
      setBusyImport(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold text-slate-900 dark:text-white">RLB-60 Import &amp; Export</h2>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Valódi RLB DBF fájlok beolvasása NAS-ról vagy feltöltéssel, séma-összevetés és RLB-60 feladás.
          </p>
        </div>

        <div className="inline-flex rounded-xl bg-slate-200/70 dark:bg-slate-800 p-1">
          <button
            onClick={() => setActiveTab("import")}
            className={`px-4 py-2 text-sm font-semibold rounded-lg transition ${
              activeTab === "import"
                ? "bg-white dark:bg-slate-900 text-indigo-700 dark:text-indigo-300 shadow-sm"
                : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
            }`}
          >
            RLB Import &amp; Séma ellenőrző
          </button>
          <button
            onClick={() => setActiveTab("export")}
            className={`px-4 py-2 text-sm font-semibold rounded-lg transition ${
              activeTab === "export"
                ? "bg-white dark:bg-slate-900 text-indigo-700 dark:text-indigo-300 shadow-sm"
                : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
            }`}
          >
            RLB Export (DBF / CSV / ZIP)
          </button>
        </div>
      </div>

      {msg && (
        <div
          className={`p-4 rounded-xl text-sm border ${
            msg.type === "ok"
              ? "bg-emerald-50 text-emerald-800 border-emerald-200"
              : "bg-red-50 text-red-800 border-red-200"
          }`}
        >
          {msg.text}
        </div>
      )}

      {activeTab === "import" ? (
        <div className="space-y-6">
          {/* Cél ügyfél és import beállítások */}
          <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-5 space-y-4">
            <h3 className="font-semibold text-slate-900 dark:text-white flex items-center gap-2">
              <Database className="w-4 h-4 text-indigo-600" /> Import célbeállítások
            </h3>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">Cél ügyfél</label>
                <select
                  value={clientId}
                  onChange={(e) => setClientId(e.target.value)}
                  className="w-full px-3 py-2 border rounded-lg text-sm"
                >
                  {clients.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name} ({c.tax_number})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">
                  Alapértelmezett irány (ha nincs IRANY mező)
                </label>
                <select
                  value={importDirection}
                  onChange={(e) => setImportDirection(e.target.value as "OUTBOUND" | "INBOUND")}
                  className="w-full px-3 py-2 border rounded-lg text-sm"
                >
                  <option value="OUTBOUND">Kimenő / Vevői (V)</option>
                  <option value="INBOUND">Bejövő / Szállítói (S)</option>
                </select>
              </div>
              <div className="flex items-end pb-2">
                <label className="inline-flex items-center gap-2 text-sm text-slate-700">
                  <input
                    type="checkbox"
                    checked={markAsBooked}
                    onChange={(e) => setMarkAsBooked(e.target.checked)}
                  />
                  Párosított NAV számlák könyveltként jelölése
                </label>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* NAS csatolt könyvtár */}
            <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-5 space-y-4">
              <div className="flex items-center justify-between">
                <h3 className="font-semibold text-slate-900 dark:text-white flex items-center gap-2">
                  <HardDrive className="w-4 h-4 text-indigo-600" /> NAS RLB könyvtár (csak olvasás)
                </h3>
                <button
                  onClick={loadNas}
                  className="inline-flex items-center gap-1 text-xs text-indigo-600 hover:underline"
                >
                  <RefreshCw className="w-3.5 h-3.5" /> Frissítés
                </button>
              </div>
              <p className="text-xs text-slate-500">
                Konténer útvonal: <code className="bg-slate-100 px-1.5 py-0.5 rounded">{nasInfo?.nas_dir || "/mnt/rlb"}</code>
              </p>

              {!nasInfo || nasInfo.files.length === 0 ? (
                <div className="p-4 rounded-lg bg-slate-50 border border-dashed border-slate-300 text-xs text-slate-600 space-y-1">
                  <p className="font-semibold">Nem található .DBF fájl a csatolt NAS könyvtárban.</p>
                  <p>
                    Csatold be a NAS RLB mappáját read-only módban a <code>docker-compose.yml</code>-ben (
                    <code>RLB_NAS_HOST_PATH=/utvonal/a/nas/rlb-hez</code> → <code>/mnt/rlb:ro</code>), és kattints a Frissítésre!
                  </p>
                </div>
              ) : (
                <div className="space-y-3">
                  <select
                    value={selectedNasFile}
                    onChange={(e) => setSelectedNasFile(e.target.value)}
                    className="w-full px-3 py-2 border rounded-lg text-sm font-mono"
                  >
                    {nasInfo.files.map((f) => (
                      <option key={f.relative_path} value={f.relative_path}>
                        {f.relative_path} ({(f.size_bytes / 1024).toFixed(1)} KB)
                      </option>
                    ))}
                  </select>
                  <div className="flex gap-2">
                    <button
                      onClick={() => handleInspectNas(selectedNasFile)}
                      disabled={busyImport || !selectedNasFile}
                      className="inline-flex items-center gap-1.5 px-3.5 py-2 bg-slate-100 hover:bg-slate-200 text-slate-800 text-xs font-semibold rounded-lg disabled:opacity-50"
                    >
                      <FileSearch className="w-4 h-4" /> Séma vizsgálata
                    </button>
                    <button
                      onClick={() => handleImportNas(selectedNasFile)}
                      disabled={busyImport || !selectedNasFile || !clientId}
                      className="inline-flex items-center gap-1.5 px-3.5 py-2 bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold rounded-lg disabled:opacity-50"
                    >
                      <Upload className="w-4 h-4" /> Importálás NAS-ról
                    </button>
                  </div>
                </div>
              )}
            </div>

            {/* Kézi DBF feltöltés */}
            <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-5 space-y-4">
              <h3 className="font-semibold text-slate-900 dark:text-white flex items-center gap-2">
                <Upload className="w-4 h-4 text-indigo-600" /> RLB .DBF fájl feltöltése
              </h3>
              <p className="text-xs text-slate-500">
                Tölts fel bármilyen valódi RLB `.DBF` fájlt (pl. `KSZLAKET.DBF`, `KSZAMLAK.DBF`, `VEVO*.DBF`, `SZALL*.DBF`) séma-ellenőrzéshez vagy importáláshoz.
              </p>
              <input
                type="file"
                accept=".dbf,.DBF"
                onChange={(e) => setUploadFile(e.target.files?.[0] || null)}
                className="block w-full text-sm file:mr-3 file:py-2 file:px-3 file:rounded-lg file:border-0 file:bg-indigo-50 file:text-indigo-700 file:font-semibold"
              />
              <div className="flex gap-2">
                <button
                  onClick={handleInspectUpload}
                  disabled={busyImport || !uploadFile}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 bg-slate-100 hover:bg-slate-200 text-slate-800 text-xs font-semibold rounded-lg disabled:opacity-50"
                >
                  <FileSearch className="w-4 h-4" /> Séma vizsgálata
                </button>
                <button
                  onClick={handleImportUpload}
                  disabled={busyImport || !uploadFile || !clientId}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold rounded-lg disabled:opacity-50"
                >
                  <Upload className="w-4 h-4" /> Importálás &amp; NAV összevetés
                </button>
              </div>
            </div>
          </div>

          {/* DBF Séma Inspector eredmény */}
          {inspection && (
            <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 overflow-hidden space-y-4 p-5">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b pb-3">
                <div>
                  <h3 className="font-bold text-slate-900">
                    DBF Séma elemzés: <span className="font-mono">{inspection.filename}</span>
                  </h3>
                  <p className="text-xs text-slate-500">
                    Verzió: {inspection.dbf_version} • Kódlap: {inspection.codepage_byte} ({inspection.encoding}) •{" "}
                    {inspection.record_count} rekord • {inspection.fields.length} mező • Rekordhossz: {inspection.record_len} bájt
                  </p>
                </div>
                {inspection.diff_vs_kettos.missing_in_file.length === 0 &&
                inspection.diff_vs_kettos.extra_in_file.length === 0 ? (
                  <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-emerald-50 text-emerald-700 text-xs font-semibold">
                    <CheckCircle2 className="w-4 h-4" /> 100% egyezik az RLB kettős export sémával
                  </span>
                ) : (
                  <span className="text-xs text-amber-700 bg-amber-50 border border-amber-200 px-3 py-1 rounded-full">
                    Eltérés a beépített sémától (lásd a táblázatot)
                  </span>
                )}
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left">
                  <thead className="bg-slate-50 text-slate-600 uppercase">
                    <tr>
                      <th className="px-3 py-2">Mezőnév</th>
                      <th className="px-3 py-2">Típus</th>
                      <th className="px-3 py-2">Hossz</th>
                      <th className="px-3 py-2">Tizedes</th>
                      <th className="px-3 py-2">Kettős export egyezés</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 font-mono">
                    {inspection.fields.map((f) => (
                      <tr key={f.name}>
                        <td className="px-3 py-1.5 font-semibold text-slate-900">{f.name}</td>
                        <td className="px-3 py-1.5">{f.type}</td>
                        <td className="px-3 py-1.5">{f.length}</td>
                        <td className="px-3 py-1.5">{f.decimals}</td>
                        <td className="px-3 py-1.5 font-sans">
                          {f.matches_kettos ? (
                            <span className="text-emerald-700">Egyezik</span>
                          ) : (
                            <span className="text-amber-600">Eltér / egyedi</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {inspection.sample_rows.length > 0 && (
                <div>
                  <h4 className="text-xs font-semibold text-slate-700 mb-2">
                    Első {inspection.sample_rows.length} rekord (előnézet):
                  </h4>
                  <pre className="p-3 bg-slate-900 text-slate-100 rounded-lg text-xs overflow-x-auto">
                    {JSON.stringify(inspection.sample_rows, null, 2)}
                  </pre>
                </div>
              )}
            </div>
          )}
        </div>
      ) : (
        <div className="space-y-6">
          <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-5 space-y-4">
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
          </div>

          <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 overflow-hidden">
            <div className="px-5 py-3 border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/60 flex items-center justify-between">
              <span className="text-sm font-semibold text-slate-800 dark:text-slate-200">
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
      )}
    </div>
  );
}
