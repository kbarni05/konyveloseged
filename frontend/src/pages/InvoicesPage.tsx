import React, { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  ArrowDownLeft,
  ArrowUpRight,
  Code2,
  FileCheck2,
  Globe,
  Link2,
  MessageSquarePlus,
  Search,
  ShieldCheck,
  Upload,
  X,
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

  // NAV lánc és ellenőrzés modal
  const [navInfoModal, setNavInfoModal] = useState<{
    invoice_number: string;
    exists_in_nav: boolean;
    env: string;
    elements: {
      invoice_number: string;
      invoice_operation: string;
      ins_date: string;
      transaction_id: string;
      original_request_version: string;
    }[];
  } | null>(null);

  // Külföldi / kézi számla modal
  const [showManual, setShowManual] = useState(false);
  const [mForm, setMForm] = useState({
    client_id: "",
    direction: "INBOUND",
    invoice_number: "",
    issue_date: new Date().toISOString().slice(0, 10),
    partner_name: "",
    partner_eu_vat: "",
    partner_country: "IE",
    net_amount: "",
    vat_amount: "0",
    currency: "EUR",
    exchange_rate: "398.50",
    vat_rate: "FAD",
    payment_method: "CARD",
    notes: "",
  });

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
      if (!mForm.client_id && cls.length > 0) {
        setMForm((prev) => ({ ...prev, client_id: String(cls[0].id) }));
      }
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

  const handleNavInspect = async (inv: Invoice) => {
    try {
      const [chk, chain] = await Promise.all([
        api.checkInvoiceNav(inv.id),
        api.getInvoiceNavChain(inv.id),
      ]);
      setNavInfoModal({
        invoice_number: inv.invoice_number,
        exists_in_nav: chk.exists_in_nav,
        env: chk.env,
        elements: chain.elements,
      });
    } catch (err: unknown) {
      alert(err instanceof Error ? err.message : "NAV lekérdezés sikertelen");
    }
  };

  const handleEditNote = async (inv: Invoice) => {
    const next = prompt("Belső megjegyzés / könyvelői komment a számlához:", inv.notes || "");
    if (next === null) return;
    await api.updateInvoiceNotes(inv.id, next);
    load();
  };

  const handleCreateManual = async (e: React.FormEvent) => {
    e.preventDefault();
    await api.createManualInvoice({
      ...mForm,
      client_id: Number(mForm.client_id),
      net_amount: Number(mForm.net_amount),
      vat_amount: Number(mForm.vat_amount || 0),
      exchange_rate: Number(mForm.exchange_rate || 1),
    });
    setShowManual(false);
    setMForm((prev) => ({ ...prev, invoice_number: "", partner_name: "", net_amount: "", notes: "" }));
    load();
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold text-slate-900 dark:text-white">
            Számlák (NAV 3.0 &amp; Külföldi / Kézi)
          </h2>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Szinkronizált NAV számlák, külföldi bizonylatok (Meta, Google, AWS stb.), számlakép-párosítás és kommentek.
          </p>
        </div>
        <button
          onClick={() => setShowManual(true)}
          className="inline-flex items-center gap-2 px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-semibold rounded-lg"
        >
          <Globe className="w-4 h-4" /> Külföldi / Kézi számla
        </button>
      </div>

      <div className="bg-white dark:bg-slate-900 p-4 rounded-xl border border-slate-200 dark:border-slate-800 flex flex-wrap gap-3 items-center">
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

        <label className="inline-flex items-center gap-2 text-sm text-slate-700 dark:text-slate-300 px-2">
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
            className="px-4 py-2 bg-slate-900 dark:bg-indigo-600 text-white text-sm font-medium rounded-lg hover:bg-slate-800 dark:hover:bg-indigo-700"
          >
            Szűrés
          </button>
        </div>
      </div>

      <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 overflow-hidden">
        {loading ? (
          <div className="p-8 text-center text-slate-500 dark:text-slate-400">Betöltés...</div>
        ) : invoices.length === 0 ? (
          <div className="p-8 text-center text-slate-500 dark:text-slate-400 text-sm">
            Nincs a szűrésnek megfelelő számla.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-slate-50 dark:bg-slate-800/80 text-slate-600 dark:text-slate-300 text-xs uppercase">
                <tr>
                  <th className="px-4 py-3">Irány</th>
                  <th className="px-4 py-3">Számlaszám</th>
                  <th className="px-4 py-3">Ügyfél / Partner</th>
                  <th className="px-4 py-3">Kelt / Telj.</th>
                  <th className="px-4 py-3 text-right">Nettó / Bruttó</th>
                  <th className="px-4 py-3">Számlakép párosítás</th>
                  <th className="px-4 py-3">RLB</th>
                  <th className="px-4 py-3">Művelet</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {invoices.map((inv) => {
                  const clientDocs = docs.filter((d) => d.client_id === inv.client_id);
                  return (
                    <tr key={inv.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                      <td className="px-4 py-3">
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
                      <td className="px-4 py-3">
                        <div className="font-mono font-semibold text-slate-900 dark:text-white">
                          {inv.invoice_number}
                        </div>
                        <div className="text-xs text-slate-400">
                          ÁFA: {inv.vat_rate} • {inv.source === "manual" ? "Kézi/Külföldi" : "NAV"}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <div className="font-medium text-slate-900 dark:text-white">{inv.partner_name}</div>
                        <div className="text-xs text-slate-500 dark:text-slate-400">
                          {inv.client_name} • {inv.partner_tax_number || inv.partner_eu_vat || "-"}
                        </div>
                        {inv.notes && (
                          <div className="text-[11px] text-indigo-600 dark:text-indigo-400 mt-0.5 truncate max-w-[220px]">
                            Megj.: {inv.notes}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-600 dark:text-slate-400">
                        <div>{inv.issue_date}</div>
                        <div className="text-slate-400">{inv.delivery_date || "-"}</div>
                      </td>
                      <td className="px-4 py-3 text-right">
                        <div className="font-semibold text-slate-900 dark:text-white">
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
                              className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700 dark:text-emerald-300 bg-emerald-50 dark:bg-emerald-950/60 px-2 py-1 rounded-lg hover:bg-emerald-100"
                            >
                              <FileCheck2 className="w-3.5 h-3.5" />
                              <span className="max-w-[110px] truncate">{inv.document_filename}</span>
                            </button>
                          ) : (
                            <label className="cursor-pointer inline-flex items-center gap-1 text-xs font-medium text-amber-700 dark:text-amber-300 bg-amber-50 dark:bg-amber-950/60 border border-amber-200 dark:border-amber-700 px-2 py-1 rounded-lg">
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
                              className="text-xs border rounded px-1.5 py-1 max-w-[100px]"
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
                          <span className="text-xs font-medium text-emerald-700 dark:text-emerald-300 bg-emerald-50 dark:bg-emerald-950/60 px-2 py-0.5 rounded-full">
                            Exportálva
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 text-xs text-slate-500 dark:text-slate-400">
                            <Link2 className="w-3 h-3" /> Várakozik
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3 space-x-1 whitespace-nowrap">
                        <button
                          onClick={() => handleEditNote(inv)}
                          title="Megjegyzés / komment"
                          className="p-1.5 text-slate-500 hover:text-indigo-500 rounded"
                        >
                          <MessageSquarePlus className="w-4 h-4" />
                        </button>
                        {inv.source !== "manual" && (
                          <>
                            <button
                              onClick={() => handleNavInspect(inv)}
                              title="NAV 3.0 ellenőrzés és módosítási lánc (/queryInvoiceCheck & /queryInvoiceChainDigest)"
                              className="p-1.5 text-slate-500 hover:text-emerald-500 rounded"
                            >
                              <ShieldCheck className="w-4 h-4" />
                            </button>
                            <button
                              onClick={() =>
                                api.downloadProtected(
                                  `/api/invoices/${inv.id}/xml`,
                                  `${inv.invoice_number}.xml`
                                )
                              }
                              title="NAV 3.0 XML letöltése"
                              className="p-1.5 text-slate-500 hover:text-indigo-500 rounded"
                            >
                              <Code2 className="w-4 h-4" />
                            </button>
                          </>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* NAV 3.0 ellenőrzés és módosítási lánc modal */}
      {navInfoModal && (
        <div className="fixed inset-0 bg-black/60 z-50 flex items-center justify-center p-4">
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl max-w-lg w-full p-6 space-y-4">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="text-lg font-bold text-slate-900 dark:text-white">
                  NAV 3.0 Ellenőrzés: <span className="font-mono">{navInfoModal.invoice_number}</span>
                </h3>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Környezet: {navInfoModal.env.toUpperCase()}
                </p>
              </div>
              <button onClick={() => setNavInfoModal(null)}>
                <X className="w-5 h-5 text-slate-400" />
              </button>
            </div>
            <div
              className={`p-3 rounded-xl text-sm font-medium ${
                navInfoModal.exists_in_nav
                  ? "bg-emerald-50 dark:bg-emerald-950/60 text-emerald-800 dark:text-emerald-200 border border-emerald-200 dark:border-emerald-800"
                  : "bg-amber-50 dark:bg-amber-950/60 text-amber-800 dark:text-amber-200 border border-amber-200 dark:border-amber-800"
              }`}
            >
              /queryInvoiceCheck:{" "}
              {navInfoModal.exists_in_nav
                ? "A számla érvényesen szerepel a NAV Online Számla rendszerében."
                : "A számla nem található a NAV rendszerében."}
            </div>
            <div>
              <h4 className="text-xs font-semibold text-slate-600 dark:text-slate-400 uppercase mb-2">
                Módosítási / Sztornó lánc (/queryInvoiceChainDigest)
              </h4>
              <div className="space-y-2">
                {navInfoModal.elements.map((el, i) => (
                  <div
                    key={i}
                    className="p-3 rounded-lg bg-slate-50 dark:bg-slate-800/70 text-xs flex items-center justify-between"
                  >
                    <div>
                      <div className="font-mono font-semibold text-slate-900 dark:text-white">
                        {el.invoice_number} ({el.invoice_operation})
                      </div>
                      <div className="text-slate-500 dark:text-slate-400">
                        Tranzakció: {el.transaction_id} • v{el.original_request_version}
                      </div>
                    </div>
                    <span className="font-mono text-slate-400">{el.ins_date?.slice(0, 10)}</span>
                  </div>
                ))}
                {navInfoModal.elements.length === 0 && (
                  <p className="text-xs text-slate-500">Nincs módosítási lánc adat.</p>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Külföldi / Kézi számla modal */}
      {showManual && (
        <div className="fixed inset-0 bg-black/60 z-50 flex items-center justify-center p-4">
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl max-w-xl w-full p-6">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-lg font-bold text-slate-900 dark:text-white">
                Külföldi / Kézi számla rögzítése
              </h3>
              <button onClick={() => setShowManual(false)}>
                <X className="w-5 h-5 text-slate-400" />
              </button>
            </div>
            <form onSubmit={handleCreateManual} className="space-y-3">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-600 dark:text-slate-300 mb-1">
                    Ügyfél
                  </label>
                  <select
                    required
                    value={mForm.client_id}
                    onChange={(e) => setMForm({ ...mForm, client_id: e.target.value })}
                    className="w-full px-3 py-2 border rounded-lg text-sm"
                  >
                    {clients.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 dark:text-slate-300 mb-1">
                    Irány
                  </label>
                  <select
                    value={mForm.direction}
                    onChange={(e) => setMForm({ ...mForm, direction: e.target.value })}
                    className="w-full px-3 py-2 border rounded-lg text-sm"
                  >
                    <option value="INBOUND">Bejövő (szállító – pl. Meta, Google, AWS)</option>
                    <option value="OUTBOUND">Kimenő (vevő)</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 dark:text-slate-300 mb-1">
                    Számlaszám *
                  </label>
                  <input
                    required
                    placeholder="FBADS-2026-1234"
                    value={mForm.invoice_number}
                    onChange={(e) => setMForm({ ...mForm, invoice_number: e.target.value })}
                    className="w-full px-3 py-2 border rounded-lg text-sm font-mono"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 dark:text-slate-300 mb-1">
                    Kiállítás kelte *
                  </label>
                  <input
                    type="date"
                    required
                    value={mForm.issue_date}
                    onChange={(e) => setMForm({ ...mForm, issue_date: e.target.value })}
                    className="w-full px-3 py-2 border rounded-lg text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 dark:text-slate-300 mb-1">
                    Partner neve *
                  </label>
                  <input
                    required
                    placeholder="Meta Platforms Ireland Ltd."
                    value={mForm.partner_name}
                    onChange={(e) => setMForm({ ...mForm, partner_name: e.target.value })}
                    className="w-full px-3 py-2 border rounded-lg text-sm"
                  />
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="block text-xs font-medium text-slate-600 dark:text-slate-300 mb-1">
                      EU adószám
                    </label>
                    <input
                      placeholder="IE9692928F"
                      value={mForm.partner_eu_vat}
                      onChange={(e) => setMForm({ ...mForm, partner_eu_vat: e.target.value })}
                      className="w-full px-2.5 py-2 border rounded-lg text-sm font-mono"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-slate-600 dark:text-slate-300 mb-1">
                      Országkód
                    </label>
                    <input
                      value={mForm.partner_country}
                      onChange={(e) => setMForm({ ...mForm, partner_country: e.target.value })}
                      className="w-full px-2.5 py-2 border rounded-lg text-sm uppercase"
                    />
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="block text-xs font-medium text-slate-600 dark:text-slate-300 mb-1">
                      Nettó összeg *
                    </label>
                    <input
                      type="number"
                      step="0.01"
                      required
                      value={mForm.net_amount}
                      onChange={(e) => setMForm({ ...mForm, net_amount: e.target.value })}
                      className="w-full px-2.5 py-2 border rounded-lg text-sm"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-slate-600 dark:text-slate-300 mb-1">
                      ÁFA összeg
                    </label>
                    <input
                      type="number"
                      step="0.01"
                      value={mForm.vat_amount}
                      onChange={(e) => setMForm({ ...mForm, vat_amount: e.target.value })}
                      className="w-full px-2.5 py-2 border rounded-lg text-sm"
                    />
                  </div>
                </div>
                <div className="grid grid-cols-3 gap-2">
                  <div>
                    <label className="block text-xs font-medium text-slate-600 dark:text-slate-300 mb-1">
                      Deviza
                    </label>
                    <input
                      value={mForm.currency}
                      onChange={(e) => setMForm({ ...mForm, currency: e.target.value })}
                      className="w-full px-2 py-2 border rounded-lg text-sm uppercase"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-slate-600 dark:text-slate-300 mb-1">
                      Árfolyam
                    </label>
                    <input
                      type="number"
                      step="0.01"
                      value={mForm.exchange_rate}
                      onChange={(e) => setMForm({ ...mForm, exchange_rate: e.target.value })}
                      className="w-full px-2 py-2 border rounded-lg text-sm"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-slate-600 dark:text-slate-300 mb-1">
                      ÁFA kód
                    </label>
                    <input
                      value={mForm.vat_rate}
                      onChange={(e) => setMForm({ ...mForm, vat_rate: e.target.value })}
                      className="w-full px-2 py-2 border rounded-lg text-sm"
                    />
                  </div>
                </div>
              </div>
              <input
                placeholder="Megjegyzés (opcionális)"
                value={mForm.notes}
                onChange={(e) => setMForm({ ...mForm, notes: e.target.value })}
                className="w-full px-3 py-2 border rounded-lg text-sm"
              />
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowManual(false)}
                  className="px-4 py-2 text-sm text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-lg"
                >
                  Mégse
                </button>
                <button
                  type="submit"
                  className="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-semibold rounded-lg"
                >
                  Számla mentése
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
