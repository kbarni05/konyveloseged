import React, { useEffect, useState } from "react";
import { api } from "../api";
import { Client } from "../types";

interface Preview {
  kind: string;
  bank?: string;
  format?: string;
  transactions?: number;
  credit?: string;
  debit?: string;
  net?: string;
  period?: string;
  target?: string;
  identified?: boolean;
  first_rows?: { booking_date: string; description: string; amount: string }[];
}

interface Suggestion {
  preview?: Preview | null;
  identity: {
    owner_name?: string | null;
    account?: string | null;
    period?: string | null;
  };
  match: { client_id: number; client_name: string; reason: string } | null;
  reason: string;
}

interface Props {
  documentId: number;
  filename: string;
  clients: Client[];
  onClose: () => void;
  onDone: (path: string) => void;
}

/**
 * Jóváhagyás: a bankkivonat áthelyezése a NAS-on a cég mappájába.
 * A felismerés a kivonat fejlécéből jön (számlaszám, majd név), a döntés a
 * felhasználóé: a felajánlott cég, egy másik meglévő cég, vagy új cég.
 */
export default function PublishDialog({ documentId, filename, clients, onClose, onDone }: Props) {
  const [suggestion, setSuggestion] = useState<Suggestion | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [newName, setNewName] = useState("");
  const [newTax, setNewTax] = useState("");
  const [mode, setMode] = useState<"suggested" | "existing" | "new">("suggested");
  const [chosenClient, setChosenClient] = useState<string>("");

  useEffect(() => {
    let alive = true;
    api
      .suggestClient(documentId)
      .then((data) => {
        if (!alive) return;
        setSuggestion(data);
        setNewName(data.identity?.owner_name || "");
        setMode(data.match ? "suggested" : "new");
      })
      .catch((err) => alive && setError(err instanceof Error ? err.message : "Hiba"))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [documentId]);

  const publish = async () => {
    setBusy(true);
    setError(null);
    try {
      const payload: Record<string, unknown> = {};
      if (mode === "suggested" && suggestion?.match) {
        payload.client_id = suggestion.match.client_id;
      } else if (mode === "existing" && chosenClient) {
        payload.client_id = Number(chosenClient);
      } else {
        payload.new_client = { name: newName.trim(), tax_number: newTax.trim() || undefined };
      }
      const result = await api.publishDocument(documentId, payload);
      onDone(result.path);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Nem sikerült áthelyezni.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
      <div className="w-full max-w-lg rounded-xl bg-white p-5 shadow-xl dark:bg-slate-800">
        <h3 className="text-lg font-semibold text-slate-900 dark:text-slate-100">
          Jóváhagyás és áthelyezés
        </h3>
        <p className="mt-1 truncate text-sm text-slate-500 dark:text-slate-400">{filename}</p>

        {loading && <p className="mt-4 text-sm text-slate-500">Kivonat olvasása…</p>}

        {!loading && suggestion && (
          <div className="mt-4 space-y-3 text-sm">
            <div className="rounded-lg bg-slate-50 p-3 dark:bg-slate-900/40">
              <div className="text-xs uppercase tracking-wide text-slate-400">A kivonat szerint</div>
              <div className="mt-1 font-medium text-slate-800 dark:text-slate-200">
                {suggestion.identity.owner_name || "ismeretlen tulajdonos"}
              </div>
              <div className="text-slate-500">
                {suggestion.identity.account || "nincs számlaszám"} ·{" "}
                {suggestion.identity.period || "nincs időszak"}
              </div>
            </div>

            {suggestion.preview && (
              <div className="rounded-lg border border-indigo-200 bg-indigo-50/60 p-3 dark:border-indigo-900 dark:bg-indigo-950/30">
                <div className="text-xs uppercase tracking-wide text-indigo-500">
                  Amit importálunk
                </div>
                <div className="mt-1 grid grid-cols-2 gap-x-4 gap-y-1 text-xs text-slate-700 dark:text-slate-300">
                  <span>Bank: <b>{suggestion.preview.bank || "?"}</b></span>
                  <span>Tételek: <b>{suggestion.preview.transactions ?? 0}</b></span>
                  <span>Jóváírás: <b>{suggestion.preview.credit} Ft</b></span>
                  <span>Terhelés: <b>{suggestion.preview.debit} Ft</b></span>
                  <span>Egyenleg: <b>{suggestion.preview.net} Ft</b></span>
                  <span>Időszak: <b>{suggestion.preview.period || "?"}</b></span>
                </div>
                {suggestion.preview.first_rows && suggestion.preview.first_rows.length > 0 && (
                  <ul className="mt-2 space-y-0.5 text-xs text-slate-600 dark:text-slate-400">
                    {suggestion.preview.first_rows.map((row, i) => (
                      <li key={i} className="truncate">
                        {row.booking_date} · {row.description} · <b>{row.amount}</b>
                      </li>
                    ))}
                  </ul>
                )}
                {suggestion.preview.target && (
                  <div className="mt-2 break-all rounded bg-white/70 p-2 font-mono text-[11px] text-slate-600 dark:bg-slate-900/60 dark:text-slate-300">
                    → {suggestion.preview.target}
                  </div>
                )}
              </div>
            )}

            {suggestion.match && (
              <label className="flex cursor-pointer items-start gap-2 rounded-lg border p-3 dark:border-slate-700">
                <input
                  type="radio"
                  className="mt-1"
                  checked={mode === "suggested"}
                  onChange={() => setMode("suggested")}
                />
                <span>
                  <span className="font-medium">Ez a cég: {suggestion.match.client_name}</span>
                  <span className="block text-xs text-slate-500">
                    egyezés: {suggestion.match.reason === "account" ? "számlaszám" : "név"}
                  </span>
                </span>
              </label>
            )}

            <label className="flex cursor-pointer items-start gap-2 rounded-lg border p-3 dark:border-slate-700">
              <input
                type="radio"
                className="mt-1"
                checked={mode === "existing"}
                onChange={() => setMode("existing")}
              />
              <span className="flex-1">
                <span className="font-medium">Másik meglévő cég</span>
                <select
                  className="mt-1 w-full rounded border p-1.5 text-sm dark:border-slate-600 dark:bg-slate-900"
                  value={chosenClient}
                  onChange={(e) => setChosenClient(e.target.value)}
                  disabled={mode !== "existing"}
                >
                  <option value="">— válassz —</option>
                  {clients.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name} ({c.tax_number})
                    </option>
                  ))}
                </select>
              </span>
            </label>

            <label className="flex cursor-pointer items-start gap-2 rounded-lg border p-3 dark:border-slate-700">
              <input
                type="radio"
                className="mt-1"
                checked={mode === "new"}
                onChange={() => setMode("new")}
              />
              <span className="flex-1 space-y-1">
                <span className="font-medium">Új cég létrehozása</span>
                <input
                  className="w-full rounded border p-1.5 text-sm dark:border-slate-600 dark:bg-slate-900"
                  placeholder="Cégnév"
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  disabled={mode !== "new"}
                />
                <input
                  className="w-full rounded border p-1.5 text-sm dark:border-slate-600 dark:bg-slate-900"
                  placeholder="Adószám (opcionális, az RLB mappához kell)"
                  value={newTax}
                  onChange={(e) => setNewTax(e.target.value)}
                  disabled={mode !== "new"}
                />
              </span>
            </label>
          </div>
        )}

        {error && <p className="mt-3 text-sm text-red-600">{error}</p>}

        <div className="mt-5 flex justify-end gap-2">
          <button
            onClick={onClose}
            className="rounded-lg px-3 py-2 text-sm text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-700"
          >
            Mégse
          </button>
          <button
            onClick={publish}
            disabled={busy || loading || (mode === "new" && !newName.trim()) || (mode === "existing" && !chosenClient)}
            className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
          >
            {busy ? "Áthelyezés…" : "Jóváhagyás és áthelyezés"}
          </button>
        </div>
      </div>
    </div>
  );
}
