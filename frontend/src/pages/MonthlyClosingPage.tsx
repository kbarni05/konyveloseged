import React, { useEffect, useState } from "react";
import { BellRing, CalendarDays, CheckCircle2, ChevronLeft, ChevronRight, X } from "lucide-react";
import { api } from "../api";
import { MonthlyClosingCell, MonthlyClosingRow } from "../types";

const MONTH_NAMES = ["Jan", "Feb", "Már", "Ápr", "Máj", "Jún", "Júl", "Aug", "Szep", "Okt", "Nov", "Dec"];

const STATUS_STYLE: Record<string, string> = {
  lezarva:
    "bg-emerald-100 text-emerald-800 border-emerald-300 dark:bg-emerald-950/60 dark:text-emerald-300 dark:border-emerald-700",
  feltoltve:
    "bg-sky-100 text-sky-800 border-sky-300 dark:bg-sky-950/60 dark:text-sky-300 dark:border-sky-700",
  hianyos:
    "bg-amber-100 text-amber-800 border-amber-300 dark:bg-amber-950/60 dark:text-amber-300 dark:border-amber-700",
  ures: "bg-slate-100 text-slate-400 border-slate-200 dark:bg-slate-800/60 dark:text-slate-500 dark:border-slate-700",
};

const STATUS_LABEL: Record<string, string> = {
  lezarva: "Lezárva",
  feltoltve: "Feltöltve",
  hianyos: "Hiányos",
  ures: "—",
};

export default function MonthlyClosingPage() {
  const [year, setYear] = useState(new Date().getFullYear());
  const [rows, setRows] = useState<MonthlyClosingRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState("");

  const [selected, setSelected] = useState<{
    row: MonthlyClosingRow;
    cell: MonthlyClosingCell;
  } | null>(null);
  const [editStatus, setEditStatus] = useState<"hianyos" | "feltoltve" | "lezarva">("hianyos");
  const [editBankOk, setEditBankOk] = useState(false);
  const [editNotes, setEditNotes] = useState("");

  const load = () => {
    setLoading(true);
    api
      .getClosingMatrix(year)
      .then((res) => setRows(res.rows))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
  }, [year]);

  const openCell = (row: MonthlyClosingRow, cell: MonthlyClosingCell) => {
    setSelected({ row, cell });
    setEditStatus(cell.status === "ures" ? "hianyos" : cell.status);
    setEditBankOk(cell.bank_statement_ok);
    setEditNotes(cell.notes || "");
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selected) return;
    await api.updateClosing(selected.row.client_id, year, selected.cell.month, {
      status: editStatus,
      bank_statement_ok: editBankOk,
      notes: editNotes,
    });
    setSelected(null);
    setNotice("Havi zárás státusz mentve.");
    load();
  };

  const handleRequest = async () => {
    if (!selected) return;
    const res = await api.requestMonthMaterials(selected.row.client_id, year, selected.cell.month);
    setNotice(res.message);
    setSelected(null);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold text-slate-900 dark:text-white flex items-center gap-2">
            <CalendarDays className="w-6 h-6 text-indigo-600 dark:text-indigo-400" />
            Havi zárás mátrix
          </h2>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            ÜgyfélSegéd-szerű havi áttekintés: egy pillantással látható a hiányos, feltöltött és lezárt hónapok állapota.
          </p>
        </div>

        <div className="flex items-center gap-2 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl px-2 py-1">
          <button
            onClick={() => setYear((y) => y - 1)}
            className="p-1.5 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-lg"
          >
            <ChevronLeft className="w-4 h-4" />
          </button>
          <span className="font-bold text-sm px-3">{year}</span>
          <button
            onClick={() => setYear((y) => y + 1)}
            className="p-1.5 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-lg"
          >
            <ChevronRight className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Jelmagyarázat */}
      <div className="flex flex-wrap gap-3 text-xs">
        {(["lezarva", "feltoltve", "hianyos", "ures"] as const).map((st) => (
          <span key={st} className={`px-3 py-1 rounded-full border font-medium ${STATUS_STYLE[st]}`}>
            {st === "ures" ? "Nincs adat" : STATUS_LABEL[st]}
          </span>
        ))}
      </div>

      {notice && (
        <div className="p-3.5 rounded-xl bg-emerald-50 dark:bg-emerald-950/50 text-emerald-800 dark:text-emerald-200 border border-emerald-200 dark:border-emerald-800 text-sm flex items-center justify-between">
          <span className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4" /> {notice}
          </span>
          <button onClick={() => setNotice("")}>
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 overflow-hidden">
        {loading ? (
          <div className="p-8 text-center text-slate-500 dark:text-slate-400">Betöltés...</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-slate-50 dark:bg-slate-800/80 text-slate-600 dark:text-slate-300 text-xs uppercase">
                <tr>
                  <th className="px-4 py-3 min-w-[200px]">Ügyfél</th>
                  {MONTH_NAMES.map((m) => (
                    <th key={m} className="px-2 py-3 text-center">
                      {m}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {rows.map((r) => (
                  <tr key={r.client_id} className="hover:bg-slate-50/70 dark:hover:bg-slate-800/40">
                    <td className="px-4 py-3">
                      <div className="font-semibold text-slate-900 dark:text-white">{r.client_name}</div>
                      <div className="text-xs text-slate-500 dark:text-slate-400 font-mono">
                        {r.tax_number}
                      </div>
                    </td>
                    {r.months.map((c) => (
                      <td key={c.month} className="px-1.5 py-2.5 text-center">
                        <button
                          onClick={() => openCell(r, c)}
                          title={`${MONTH_NAMES[c.month - 1]}: ${c.invoice_count} számla, ${c.missing_doc_count} hiányzó kép`}
                          className={`w-full min-w-[54px] px-1.5 py-2 rounded-lg border text-[11px] font-semibold transition hover:scale-105 ${STATUS_STYLE[c.status]}`}
                        >
                          <div>{STATUS_LABEL[c.status]}</div>
                          {c.invoice_count > 0 && (
                            <div className="text-[10px] opacity-80 mt-0.5">
                              {c.missing_doc_count > 0 ? `${c.missing_doc_count} hiány` : `${c.invoice_count} db`}
                            </div>
                          )}
                        </button>
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Hónap részletező / státuszváltó modal */}
      {selected && (
        <div className="fixed inset-0 bg-black/60 z-50 flex items-center justify-center p-4">
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl max-w-md w-full p-6 space-y-4">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="font-bold text-lg text-slate-900 dark:text-white">
                  {selected.row.client_name}
                </h3>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Időszak: {year}. {MONTH_NAMES[selected.cell.month - 1]} ({year}.{String(selected.cell.month).padStart(2, "0")})
                </p>
              </div>
              <button onClick={() => setSelected(null)}>
                <X className="w-5 h-5 text-slate-400" />
              </button>
            </div>

            <div className="grid grid-cols-3 gap-2 text-center bg-slate-50 dark:bg-slate-800/70 rounded-xl p-3 text-xs">
              <div>
                <p className="text-slate-500 dark:text-slate-400">Számlák</p>
                <p className="text-lg font-bold text-slate-900 dark:text-white">
                  {selected.cell.invoice_count}
                </p>
              </div>
              <div>
                <p className="text-slate-500 dark:text-slate-400">Hiányzó kép</p>
                <p className="text-lg font-bold text-amber-600 dark:text-amber-400">
                  {selected.cell.missing_doc_count}
                </p>
              </div>
              <div>
                <p className="text-slate-500 dark:text-slate-400">Bankkivonat</p>
                <p className="text-lg font-bold text-indigo-600 dark:text-indigo-400">
                  {selected.cell.bank_statement_count}
                </p>
              </div>
            </div>

            <form onSubmit={handleSave} className="space-y-3">
              <div>
                <label className="block text-xs font-medium text-slate-600 dark:text-slate-300 mb-1">
                  Hónap státusza
                </label>
                <select
                  value={editStatus}
                  onChange={(e) => setEditStatus(e.target.value as typeof editStatus)}
                  className="w-full px-3 py-2 border rounded-lg text-sm"
                >
                  <option value="hianyos">Hiányos (anyagokra vár)</option>
                  <option value="feltoltve">Feltöltve (ellenőrzés alatt)</option>
                  <option value="lezarva">Lezárva (RLB-be könyvelve)</option>
                </select>
              </div>

              <label className="inline-flex items-center gap-2 text-sm text-slate-700 dark:text-slate-300">
                <input
                  type="checkbox"
                  checked={editBankOk}
                  onChange={(e) => setEditBankOk(e.target.checked)}
                />
                Havi bankkivonat rendben megérkezett
              </label>

              <div>
                <label className="block text-xs font-medium text-slate-600 dark:text-slate-300 mb-1">
                  Belső megjegyzés
                </label>
                <textarea
                  rows={2}
                  value={editNotes}
                  onChange={(e) => setEditNotes(e.target.value)}
                  className="w-full px-3 py-2 border rounded-lg text-sm"
                />
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 pt-2">
                <button
                  type="button"
                  onClick={handleRequest}
                  className="inline-flex items-center gap-1.5 px-3 py-2 bg-amber-50 hover:bg-amber-100 dark:bg-amber-950/60 dark:hover:bg-amber-900/60 text-amber-800 dark:text-amber-300 border border-amber-200 dark:border-amber-700 text-xs font-semibold rounded-lg"
                >
                  <BellRing className="w-3.5 h-3.5" /> Havi bekérés küldése
                </button>
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => setSelected(null)}
                    className="px-3 py-2 text-sm text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-lg"
                  >
                    Mégse
                  </button>
                  <button
                    type="submit"
                    className="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-semibold rounded-lg"
                  >
                    Mentés
                  </button>
                </div>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
