import React, { useEffect, useState } from "react";
import {
  BellRing,
  Copy,
  ExternalLink,
  MessageSquare,
  Plus,
  RefreshCw,
  Search,
  Send,
  Settings2,
  ShieldCheck,
  Trash2,
  X,
} from "lucide-react";
import { api } from "../api";
import { Client, MessageItem } from "../types";

const emptyForm = {
  name: "",
  tax_number: "",
  bank_account: "",
  eu_vat_number: "",
  address: "",
  contact_name: "",
  contact_email: "",
  contact_phone: "",
  bookkeeping_type: "kettos" as "kettos" | "egyszeres",
  nav_env: "demo" as "demo" | "test" | "prod",
  nav_login: "",
  nav_password: "",
  nav_signature_key: "",
  nav_exchange_key: "",
};

export default function ClientsPage() {
  const [clients, setClients] = useState<Client[]>([]);
  const [loading, setLoading] = useState(true);
  const [banner, setBanner] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const [showModal, setShowModal] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [form, setForm] = useState(emptyForm);

  const [syncClient, setSyncClient] = useState<Client | null>(null);
  const today = new Date().toISOString().slice(0, 10);
  const monthAgo = new Date(Date.now() - 30 * 86400 * 1000).toISOString().slice(0, 10);
  const [syncFrom, setSyncFrom] = useState(monthAgo);
  const [syncTo, setSyncTo] = useState(today);
  const [syncDir, setSyncDir] = useState("BOTH");
  const [syncing, setSyncing] = useState(false);

  const [chatClient, setChatClient] = useState<Client | null>(null);
  const [messages, setMessages] = useState<MessageItem[]>([]);
  const [chatInput, setChatInput] = useState("");

  // NAV Adószám lekérdező modal (queryTaxpayer)
  const [taxLookupClient, setTaxLookupClient] = useState<Client | null>(null);
  const [lookupTaxNum, setLookupTaxNum] = useState("");
  const [lookupLoading, setLookupLoading] = useState(false);
  const [lookupResult, setLookupResult] = useState<{
    valid: boolean;
    tax_number_full?: string;
    taxpayer_name?: string;
    address?: string;
    message?: string;
  } | null>(null);

  const load = () => {
    setLoading(true);
    api
      .listClients()
      .then(setClients)
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
  }, []);

  const openCreate = () => {
    setEditingId(null);
    setForm(emptyForm);
    setShowModal(true);
  };

  const openEdit = (c: Client) => {
    setEditingId(c.id);
    setForm({
      name: c.name,
      tax_number: c.tax_number,
      bank_account: (c as Client & { bank_account?: string | null }).bank_account || "",
      eu_vat_number: c.eu_vat_number || "",
      address: c.address || "",
      contact_name: c.contact_name || "",
      contact_email: c.contact_email || "",
      contact_phone: c.contact_phone || "",
      bookkeeping_type: c.bookkeeping_type,
      nav_env: c.nav_env,
      nav_login: c.nav_login || "",
      nav_password: "",
      nav_signature_key: "",
      nav_exchange_key: "",
    });
    setShowModal(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      if (editingId) {
        await api.updateClient(editingId, form);
        setBanner({ type: "ok", text: "Ügyfél adatai és NAV beállításai mentve." });
      } else {
        await api.createClient(form);
        setBanner({ type: "ok", text: "Új ügyfél sikeresen létrehozva." });
      }
      setShowModal(false);
      load();
    } catch (err: unknown) {
      setBanner({ type: "err", text: err instanceof Error ? err.message : "Mentési hiba" });
    }
  };

  const handleNavSync = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!syncClient) return;
    setSyncing(true);
    setBanner(null);
    try {
      const res = await api.syncNav(syncClient.id, {
        date_from: syncFrom,
        date_to: syncTo,
        direction: syncDir,
      });
      setBanner({ type: "ok", text: res.message });
      setSyncClient(null);
      load();
    } catch (err: unknown) {
      setBanner({ type: "err", text: err instanceof Error ? err.message : "NAV szinkron hiba" });
    } finally {
      setSyncing(false);
    }
  };

  const handleRequestMissing = async (c: Client) => {
    try {
      await api.requestMissingDocs(c.id);
      setBanner({
        type: "ok",
        text: `Hiányzó bizonylat-bekérő üzenet elküldve a(z) ${c.name} ügyfélportáljára!`,
      });
    } catch (err: unknown) {
      setBanner({ type: "err", text: err instanceof Error ? err.message : "Hiba" });
    }
  };

  const openChat = async (c: Client) => {
    setChatClient(c);
    const msgs = await api.getClientMessages(c.id);
    setMessages(msgs);
  };

  const sendChat = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!chatClient || !chatInput.trim()) return;
    const msg = await api.sendClientMessage(chatClient.id, chatInput.trim());
    setMessages((prev) => [...prev, msg]);
    setChatInput("");
  };

  const copyPortalLink = (token: string) => {
    const url = `${window.location.origin}/portal/${token}`;
    navigator.clipboard.writeText(url);
    setBanner({ type: "ok", text: `Ügyfél Portál link másolva: ${url}` });
  };

  const handleNavTest = async (c: Client) => {
    setBanner(null);
    try {
      const res = await api.testNavConnection(c.id);
      setBanner({ type: "ok", text: `${c.name}: ${res.message} (Token: ${res.token_preview})` });
    } catch (err: unknown) {
      setBanner({ type: "err", text: err instanceof Error ? err.message : "NAV kapcsolat hiba" });
    }
  };

  const handleTaxpayerLookup = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!taxLookupClient || !lookupTaxNum.trim()) return;
    setLookupLoading(true);
    setLookupResult(null);
    try {
      const res = await api.queryNavTaxpayer(taxLookupClient.id, lookupTaxNum.trim());
      setLookupResult(res);
    } catch (err: unknown) {
      setLookupResult({
        valid: false,
        message: err instanceof Error ? err.message : "Adószám lekérdezés sikertelen",
      });
    } finally {
      setLookupLoading(false);
    }
  };

  const handleDelete = async (c: Client) => {
    if (!confirm(`Biztosan törlöd a(z) ${c.name} ügyfelet és minden számláját?`)) return;
    await api.deleteClient(c.id);
    load();
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold text-slate-900 dark:text-white">Ügyfelek és NAV 3.0 kapcsolatok</h2>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Kezeld ügyfeleid NAV technikai felhasználóit, szinkronizálj számlákat és oszd meg az Ügyfél Portált.
          </p>
        </div>
        <button
          onClick={openCreate}
          className="inline-flex items-center gap-2 px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-semibold rounded-lg"
        >
          <Plus className="w-4 h-4" /> Új ügyfél
        </button>
      </div>

      {banner && (
        <div
          className={`p-4 rounded-xl text-sm flex items-center justify-between ${
            banner.type === "ok"
              ? "bg-emerald-50 text-emerald-800 border border-emerald-200"
              : "bg-red-50 text-red-800 border border-red-200"
          }`}
        >
          <span>{banner.text}</span>
          <button onClick={() => setBanner(null)}>
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {loading ? (
        <div className="text-slate-500">Betöltés...</div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {clients.map((c) => (
            <div key={c.id} className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-5 space-y-4">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <h3 className="text-lg font-bold text-slate-900 dark:text-white">{c.name}</h3>
                    <span className="text-xs px-2 py-0.5 rounded-full font-medium bg-indigo-50 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-300 uppercase">
                      NAV {c.nav_env}
                    </span>
                    <span className="text-xs px-2 py-0.5 rounded-full font-medium bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                      RLB {c.bookkeeping_type === "kettos" ? "Kettős" : "Egyszeres"}
                    </span>
                  </div>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
                    Adószám: <span className="font-mono">{c.tax_number}</span>
                    {c.contact_name ? ` • ${c.contact_name}` : ""}
                  </p>
                </div>
                <div className="flex items-center gap-1">
                  <button
                    onClick={() => openEdit(c)}
                    title="Beállítások / NAV kulcsok"
                    className="p-2 text-slate-500 hover:text-indigo-600 hover:bg-slate-100 rounded-lg"
                  >
                    <Settings2 className="w-4 h-4" />
                  </button>
                  <button
                    onClick={() => handleDelete(c)}
                    title="Törlés"
                    className="p-2 text-slate-400 hover:text-red-600 hover:bg-red-50 rounded-lg"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-3 gap-2 text-center bg-slate-50 dark:bg-slate-800/60 rounded-lg p-3">
                <div>
                  <p className="text-xs text-slate-500 dark:text-slate-400">Számlák</p>
                  <p className="text-lg font-bold text-slate-900 dark:text-white">{c.invoice_count}</p>
                </div>
                <div>
                  <p className="text-xs text-slate-500 dark:text-slate-400">Hiányzó kép</p>
                  <p className="text-lg font-bold text-amber-600 dark:text-amber-400">{c.missing_doc_count}</p>
                </div>
                <div>
                  <p className="text-xs text-slate-500 dark:text-slate-400">RLB várakozik</p>
                  <p className="text-lg font-bold text-emerald-600 dark:text-emerald-400">{c.unexported_rlb_count}</p>
                </div>
              </div>

              <div className="flex flex-wrap gap-2">
                <button
                  onClick={() => setSyncClient(c)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold rounded-lg"
                >
                  <RefreshCw className="w-3.5 h-3.5" /> NAV 3.0 Szinkron
                </button>
                <button
                  onClick={() => handleNavTest(c)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-emerald-50 hover:bg-emerald-100 dark:bg-emerald-950/60 dark:hover:bg-emerald-900/60 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800 text-xs font-semibold rounded-lg"
                  title="NAV 3.0 /tokenExchange kapcsolat teszt"
                >
                  <ShieldCheck className="w-3.5 h-3.5" /> NAV Teszt
                </button>
                <button
                  onClick={() => {
                    setTaxLookupClient(c);
                    setLookupTaxNum("");
                    setLookupResult(null);
                  }}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-sky-50 hover:bg-sky-100 dark:bg-sky-950/60 dark:hover:bg-sky-900/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800 text-xs font-semibold rounded-lg"
                  title="NAV 3.0 /queryTaxpayer cégkeresés"
                >
                  <Search className="w-3.5 h-3.5" /> Adószám kereső
                </button>
                <button
                  onClick={() => handleRequestMissing(c)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-amber-50 hover:bg-amber-100 text-amber-800 border border-amber-200 text-xs font-semibold rounded-lg"
                >
                  <BellRing className="w-3.5 h-3.5" /> Hiányzók bekérése
                </button>
                <button
                  onClick={() => openChat(c)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-semibold rounded-lg"
                >
                  <MessageSquare className="w-3.5 h-3.5" /> Üzenőfal
                </button>
                <button
                  onClick={() => copyPortalLink(c.portal_token)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-semibold rounded-lg"
                >
                  <Copy className="w-3.5 h-3.5" /> Portál link
                </button>
                <a
                  href={`/portal/${c.portal_token}`}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 text-indigo-600 hover:underline text-xs font-medium"
                >
                  Megnyitás <ExternalLink className="w-3 h-3" />
                </a>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Ügyfél létrehozás / szerkesztés modal */}
      {showModal && (
        <div className="fixed inset-0 bg-black/50 z-50 flex items-center justify-center p-4">
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl max-w-2xl w-full max-h-[90vh] overflow-y-auto p-6">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-lg font-bold">
                {editingId ? "Ügyfél és NAV 3.0 szerkesztése" : "Új ügyfél felvétele"}
              </h3>
              <button onClick={() => setShowModal(false)}>
                <X className="w-5 h-5 text-slate-400" />
              </button>
            </div>
            <form onSubmit={handleSave} className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">Cégnév *</label>
                  <input
                    required
                    value={form.name}
                    onChange={(e) => setForm({ ...form, name: e.target.value })}
                    className="w-full px-3 py-2 border rounded-lg text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">Adószám *</label>
                  <input
                    required
                    placeholder="12345678-2-41"
                    value={form.tax_number}
                    onChange={(e) => setForm({ ...form, tax_number: e.target.value })}
                    className="w-full px-3 py-2 border rounded-lg text-sm font-mono"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    Bankszámlaszám (a kivonat azonosításához)
                  </label>
                  <input
                    placeholder="12020304-01556232"
                    value={form.bank_account}
                    onChange={(e) => setForm({ ...form, bank_account: e.target.value })}
                    className="w-full px-3 py-2 border rounded-lg text-sm font-mono"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">Kapcsolattartó</label>
                  <input
                    value={form.contact_name}
                    onChange={(e) => setForm({ ...form, contact_name: e.target.value })}
                    className="w-full px-3 py-2 border rounded-lg text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">E-mail</label>
                  <input
                    type="email"
                    value={form.contact_email}
                    onChange={(e) => setForm({ ...form, contact_email: e.target.value })}
                    className="w-full px-3 py-2 border rounded-lg text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    RLB könyvelési mód
                  </label>
                  <select
                    value={form.bookkeeping_type}
                    onChange={(e) =>
                      setForm({ ...form, bookkeeping_type: e.target.value as "kettos" | "egyszeres" })
                    }
                    className="w-full px-3 py-2 border rounded-lg text-sm"
                  >
                    <option value="kettos">Kettős könyvvitel (KSZLAKET.DBF)</option>
                    <option value="egyszeres">Egyszeres / Pénztárkönyv (KSZAMLAK.DBF)</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    NAV Online Számla 3.0 környezet
                  </label>
                  <select
                    value={form.nav_env}
                    onChange={(e) =>
                      setForm({ ...form, nav_env: e.target.value as "demo" | "test" | "prod" })
                    }
                    className="w-full px-3 py-2 border rounded-lg text-sm"
                  >
                    <option value="demo">DEMO (Beépített szimulátor)</option>
                    <option value="test">NAV Teszt (api-test.onlineszamla.nav.gov.hu)</option>
                    <option value="prod">NAV Éles (api.onlineszamla.nav.gov.hu)</option>
                  </select>
                </div>
              </div>

              {form.nav_env !== "demo" && (
                <div className="p-4 bg-slate-50 rounded-xl border border-slate-200 space-y-3">
                  <p className="text-xs font-semibold text-slate-700">
                    NAV Online Számla 3.0 Technikai felhasználó (titkosítva tárolva)
                  </p>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <input
                      placeholder="Technikai felhasználónév (login)"
                      value={form.nav_login}
                      onChange={(e) => setForm({ ...form, nav_login: e.target.value })}
                      className="px-3 py-2 border rounded-lg text-sm"
                    />
                    <input
                      type="password"
                      placeholder="Technikai jelszó"
                      value={form.nav_password}
                      onChange={(e) => setForm({ ...form, nav_password: e.target.value })}
                      className="px-3 py-2 border rounded-lg text-sm"
                    />
                    <input
                      type="password"
                      placeholder="XML aláírókulcs (signatureKey)"
                      value={form.nav_signature_key}
                      onChange={(e) => setForm({ ...form, nav_signature_key: e.target.value })}
                      className="px-3 py-2 border rounded-lg text-sm"
                    />
                    <input
                      type="password"
                      placeholder="XML cserekulcs (exchangeKey)"
                      value={form.nav_exchange_key}
                      onChange={(e) => setForm({ ...form, nav_exchange_key: e.target.value })}
                      className="px-3 py-2 border rounded-lg text-sm"
                    />
                  </div>
                </div>
              )}

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowModal(false)}
                  className="px-4 py-2 text-sm text-slate-600 hover:bg-slate-100 rounded-lg"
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
            </form>
          </div>
        </div>
      )}

      {/* NAV szinkron modal */}
      {syncClient && (
        <div className="fixed inset-0 bg-black/50 z-50 flex items-center justify-center p-4">
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl max-w-md w-full p-6">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-lg font-bold">NAV 3.0 Számla szinkron</h3>
              <button onClick={() => setSyncClient(null)}>
                <X className="w-5 h-5 text-slate-400" />
              </button>
            </div>
            <p className="text-sm text-slate-600 mb-4">
              Ügyfél: <strong>{syncClient.name}</strong> ({syncClient.nav_env.toUpperCase()} mód)
            </p>
            <form onSubmit={handleNavSync} className="space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">Kezdő dátum</label>
                  <input
                    type="date"
                    required
                    value={syncFrom}
                    onChange={(e) => setSyncFrom(e.target.value)}
                    className="w-full px-3 py-2 border rounded-lg text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">Záró dátum</label>
                  <input
                    type="date"
                    required
                    value={syncTo}
                    onChange={(e) => setSyncTo(e.target.value)}
                    className="w-full px-3 py-2 border rounded-lg text-sm"
                  />
                </div>
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">Irány</label>
                <select
                  value={syncDir}
                  onChange={(e) => setSyncDir(e.target.value)}
                  className="w-full px-3 py-2 border rounded-lg text-sm"
                >
                  <option value="BOTH">Mindkettő (Kimenő + Bejövő)</option>
                  <option value="OUTBOUND">Csak kimenő (vevői)</option>
                  <option value="INBOUND">Csak bejövő (szállítói)</option>
                </select>
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setSyncClient(null)}
                  className="px-4 py-2 text-sm text-slate-600 hover:bg-slate-100 rounded-lg"
                >
                  Mégse
                </button>
                <button
                  type="submit"
                  disabled={syncing}
                  className="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-semibold rounded-lg disabled:opacity-50"
                >
                  {syncing ? "Szinkronizálás..." : "Letöltés NAV-ból"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* NAV queryTaxpayer adószám kereső modal */}
      {taxLookupClient && (
        <div className="fixed inset-0 bg-black/60 z-50 flex items-center justify-center p-4">
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl max-w-md w-full p-6 space-y-4">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="text-lg font-bold text-slate-900 dark:text-white">
                  NAV 3.0 Adószám lekérdezés
                </h3>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Végpont: <code>/queryTaxpayer</code> ({taxLookupClient.nav_env.toUpperCase()})
                </p>
              </div>
              <button onClick={() => setTaxLookupClient(null)}>
                <X className="w-5 h-5 text-slate-400" />
              </button>
            </div>
            <form onSubmit={handleTaxpayerLookup} className="flex gap-2">
              <input
                required
                placeholder="8 jegyű adószám (pl. 10773381)"
                value={lookupTaxNum}
                onChange={(e) => setLookupTaxNum(e.target.value)}
                className="flex-1 px-3 py-2 border rounded-lg text-sm font-mono"
              />
              <button
                type="submit"
                disabled={lookupLoading}
                className="px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-semibold rounded-lg disabled:opacity-50"
              >
                {lookupLoading ? "..." : "Lekérdezés"}
              </button>
            </form>
            {lookupResult && (
              <div
                className={`p-4 rounded-xl text-sm border space-y-1.5 ${
                  lookupResult.valid
                    ? "bg-emerald-50 dark:bg-emerald-950/50 border-emerald-200 dark:border-emerald-800 text-emerald-900 dark:text-emerald-200"
                    : "bg-red-50 dark:bg-red-950/50 border-red-200 dark:border-red-800 text-red-800 dark:text-red-200"
                }`}
              >
                {lookupResult.valid ? (
                  <>
                    <div className="font-bold">{lookupResult.taxpayer_name}</div>
                    <div className="font-mono text-xs">{lookupResult.tax_number_full}</div>
                    <div className="text-xs opacity-90">{lookupResult.address}</div>
                    <button
                      type="button"
                      onClick={() => {
                        setEditingId(null);
                        setForm({
                          ...emptyForm,
                          name: lookupResult.taxpayer_name || "",
                          tax_number: lookupResult.tax_number_full || lookupTaxNum,
                          address: lookupResult.address || "",
                        });
                        setTaxLookupClient(null);
                        setShowModal(true);
                      }}
                      className="mt-2 inline-flex items-center gap-1 px-3 py-1.5 bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold rounded-lg"
                    >
                      <Plus className="w-3.5 h-3.5" /> Új ügyfélként felvétel
                    </button>
                  </>
                ) : (
                  <div>{lookupResult.message || "Adószám nem található."}</div>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Üzenőfal drawer */}
      {chatClient && (
        <div className="fixed inset-0 bg-black/50 z-50 flex justify-end">
          <div className="bg-white dark:bg-slate-900 border-l border-slate-200 dark:border-slate-800 w-full max-w-md h-full flex flex-col shadow-2xl">
            <div className="p-4 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
              <div>
                <h3 className="font-bold text-slate-900 dark:text-white">{chatClient.name}</h3>
                <p className="text-xs text-slate-500 dark:text-slate-400">Ügyfél–Könyvelő üzenőfal</p>
              </div>
              <button onClick={() => setChatClient(null)}>
                <X className="w-5 h-5 text-slate-400" />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto p-4 space-y-3 bg-slate-50 dark:bg-slate-950/60">
              {messages.map((m) => (
                <div
                  key={m.id}
                  className={`p-3 rounded-xl text-sm whitespace-pre-wrap ${
                    m.sender_role === "accountant"
                      ? "bg-indigo-600 text-white ml-8"
                      : "bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-100 mr-8"
                  }`}
                >
                  <p className="text-[11px] opacity-75 mb-1 font-medium">{m.sender_name}</p>
                  {m.body}
                </div>
              ))}
            </div>
            <form onSubmit={sendChat} className="p-3 border-t flex gap-2">
              <input
                value={chatInput}
                onChange={(e) => setChatInput(e.target.value)}
                placeholder="Üzenet írása az ügyfélnek..."
                className="flex-1 px-3 py-2 border rounded-lg text-sm"
              />
              <button
                type="submit"
                className="px-3 py-2 bg-indigo-600 text-white rounded-lg hover:bg-indigo-700"
              >
                <Send className="w-4 h-4" />
              </button>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
