import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  Building2,
  Download,
  FileCheck2,
  FileText,
  ArrowUpRight,
  ArrowDownLeft,
} from "lucide-react";
import { api } from "../api";
import { DashboardStats } from "../types";

export default function DashboardPage() {
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api
      .dashboard()
      .then(setStats)
      .finally(() => setLoading(false));
  }, []);

  if (loading) {
    return <div className="text-slate-500">Adatok betöltése...</div>;
  }

  if (!stats) return null;

  const cards = [
    {
      label: "Aktív ügyfelek",
      value: stats.total_clients,
      icon: Building2,
      color: "bg-indigo-50 text-indigo-600 dark:bg-indigo-950/60 dark:text-indigo-400",
      to: "/clients",
    },
    {
      label: "NAV számlák összesen",
      value: stats.total_invoices,
      icon: FileText,
      color: "bg-sky-50 text-sky-600 dark:bg-sky-950/60 dark:text-sky-400",
      to: "/invoices",
    },
    {
      label: "Hiányzó számlaképek",
      value: stats.missing_documents,
      icon: AlertTriangle,
      color: "bg-amber-50 text-amber-600 dark:bg-amber-950/60 dark:text-amber-400",
      to: "/invoices?missing=true",
    },
    {
      label: "RLB exportra vár",
      value: stats.pending_rlb_export,
      icon: Download,
      color: "bg-emerald-50 text-emerald-600 dark:bg-emerald-950/60 dark:text-emerald-400",
      to: "/rlb-export",
    },
  ];

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-slate-900 dark:text-white">Vezérlőpult</h2>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Áttekintés a NAV Online Számla 3.0 szinkronról, hiányzó bizonylatokról és RLB feladásokról.
        </p>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {cards.map((c) => {
          const Icon = c.icon;
          return (
            <Link
              key={c.label}
              to={c.to}
              className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-5 hover:shadow-md transition flex items-center justify-between"
            >
              <div>
                <p className="text-xs font-medium text-slate-500 dark:text-slate-400 uppercase tracking-wide">{c.label}</p>
                <p className="text-3xl font-bold text-slate-900 dark:text-white mt-1">{c.value}</p>
              </div>
              <div className={`w-12 h-12 rounded-xl flex items-center justify-center ${c.color}`}>
                <Icon className="w-6 h-6" />
              </div>
            </Link>
          );
        })}
      </div>

      <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 overflow-hidden">
        <div className="px-6 py-4 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
          <h3 className="font-semibold text-slate-900 dark:text-white">Legutóbbi szinkronizált számlák</h3>
          <Link to="/invoices" className="text-sm text-indigo-600 dark:text-indigo-400 hover:underline font-medium">
            Összes megtekintése &rarr;
          </Link>
        </div>

        {stats.recent_invoices.length === 0 ? (
          <div className="p-8 text-center text-slate-500 text-sm">
            Még nincs szinkronizált számla. Lépj az{" "}
            <Link to="/clients" className="text-indigo-600 underline font-medium">
              Ügyfelek
            </Link>{" "}
            menübe, és indítsd el a NAV 3.0 szinkront!
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-slate-50 text-slate-600 text-xs uppercase">
                <tr>
                  <th className="px-5 py-3">Irány</th>
                  <th className="px-5 py-3">Számlaszám</th>
                  <th className="px-5 py-3">Partner</th>
                  <th className="px-5 py-3">Kelt</th>
                  <th className="px-5 py-3 text-right">Bruttó</th>
                  <th className="px-5 py-3">Számlakép</th>
                  <th className="px-5 py-3">RLB</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {stats.recent_invoices.map((inv) => (
                  <tr key={inv.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                    <td className="px-5 py-3">
                      {inv.direction === "OUTBOUND" ? (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium bg-indigo-50 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-300">
                          <ArrowUpRight className="w-3 h-3" /> Kimenő
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                          <ArrowDownLeft className="w-3 h-3" /> Bejövő
                        </span>
                      )}
                    </td>
                    <td className="px-5 py-3 font-mono font-medium text-slate-900 dark:text-white">
                      {inv.invoice_number}
                    </td>
                    <td className="px-5 py-3 text-slate-700 dark:text-slate-300">{inv.partner_name}</td>
                    <td className="px-5 py-3 text-slate-500 dark:text-slate-400">{inv.issue_date}</td>
                    <td className="px-5 py-3 text-right font-semibold">
                      {Number(inv.gross_amount).toLocaleString("hu-HU")} {inv.currency}
                    </td>
                    <td className="px-5 py-3">
                      {inv.document_id ? (
                        <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded-full">
                          <FileCheck2 className="w-3 h-3" /> Párosítva
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-xs font-medium text-amber-700 bg-amber-50 px-2 py-0.5 rounded-full">
                          <AlertTriangle className="w-3 h-3" /> Hiányzik
                        </span>
                      )}
                    </td>
                    <td className="px-5 py-3">
                      {inv.exported_to_rlb ? (
                        <span className="text-xs font-medium text-emerald-700">Exportálva</span>
                      ) : (
                        <span className="text-xs text-slate-400">Várakozik</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
