import React, { useEffect, useState } from "react";
import { CalendarClock, CheckCircle2, Circle, Clock, Plus, Trash2 } from "lucide-react";
import { api } from "../api";
import { Client, TaskItem } from "../types";

const CATEGORY_LABELS: Record<string, string> = {
  afa: "ÁFA bevallás",
  bankkivonat: "Bankkivonat",
  ber: "Bérszámfejtés / HR",
  hianypotlas: "Hiánypótlás",
  eves_zaras: "Éves zárás",
  egyeb: "Egyéb",
};

const PRIORITY_STYLE: Record<string, string> = {
  high: "bg-red-100 text-red-700 dark:bg-red-950/60 dark:text-red-300",
  normal: "bg-indigo-100 text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300",
  low: "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400",
};

export default function TasksPage() {
  const [clients, setClients] = useState<Client[]>([]);
  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [filterStatus, setFilterStatus] = useState("");
  const [clientId, setClientId] = useState("");
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState("hianypotlas");
  const [dueDate, setDueDate] = useState("");
  const [priority, setPriority] = useState<"low" | "normal" | "high">("normal");
  const [visibleToClient, setVisibleToClient] = useState(true);

  const load = async () => {
    const [cls, tsk] = await Promise.all([
      api.listClients(),
      api.listTasks({ status: filterStatus }),
    ]);
    setClients(cls);
    setTasks(tsk);
    if (!clientId && cls.length > 0) setClientId(String(cls[0].id));
  };

  useEffect(() => {
    load();
  }, [filterStatus]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!clientId || !title.trim()) return;
    await api.createTask({
      client_id: Number(clientId),
      title: title.trim(),
      category,
      due_date: dueDate || null,
      priority,
      visible_to_client: visibleToClient,
    });
    setTitle("");
    setDueDate("");
    load();
  };

  const cycleStatus = async (t: TaskItem) => {
    const next = t.status === "open" ? "in_progress" : t.status === "in_progress" ? "done" : "open";
    await api.updateTask(t.id, { status: next });
    load();
  };

  const handleDelete = async (id: number) => {
    await api.deleteTask(id);
    load();
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-slate-900 dark:text-white flex items-center gap-2">
          <CalendarClock className="w-6 h-6 text-indigo-600 dark:text-indigo-400" />
          Feladatok és Határidők
        </h2>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Könyvelői teendők, ÁFA/bér határidők és az ügyfélportálon is megjelenő hiánypótlási feladatok.
        </p>
      </div>

      <form
        onSubmit={handleCreate}
        className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-5 space-y-3"
      >
        <h3 className="font-semibold text-slate-900 dark:text-white text-sm">Új feladat rögzítése</h3>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
          <select
            required
            value={clientId}
            onChange={(e) => setClientId(e.target.value)}
            className="px-3 py-2 border rounded-lg text-sm"
          >
            {clients.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>

          <input
            required
            placeholder="Feladat megnevezése..."
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            className="lg:col-span-2 px-3 py-2 border rounded-lg text-sm"
          />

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

          <input
            type="date"
            value={dueDate}
            onChange={(e) => setDueDate(e.target.value)}
            className="px-3 py-2 border rounded-lg text-sm"
          />
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
          <div className="flex flex-wrap items-center gap-4 text-sm">
            <select
              value={priority}
              onChange={(e) => setPriority(e.target.value as "low" | "normal" | "high")}
              className="px-3 py-1.5 border rounded-lg text-xs"
            >
              <option value="low">Prioritás: Alacsony</option>
              <option value="normal">Prioritás: Normál</option>
              <option value="high">Prioritás: Sürgős</option>
            </select>

            <label className="inline-flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300">
              <input
                type="checkbox"
                checked={visibleToClient}
                onChange={(e) => setVisibleToClient(e.target.checked)}
              />
              Látható az Ügyfél Portálon
            </label>
          </div>

          <button
            type="submit"
            className="inline-flex items-center gap-1.5 px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-semibold rounded-lg"
          >
            <Plus className="w-4 h-4" /> Hozzáadás
          </button>
        </div>
      </form>

      <div className="flex gap-2">
        {[
          { k: "", l: "Összes" },
          { k: "open", l: "Nyitott" },
          { k: "in_progress", l: "Folyamatban" },
          { k: "done", l: "Kész" },
        ].map((tab) => (
          <button
            key={tab.k}
            onClick={() => setFilterStatus(tab.k)}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition ${
              filterStatus === tab.k
                ? "bg-indigo-600 text-white"
                : "bg-white dark:bg-slate-900 text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-800"
            }`}
          >
            {tab.l}
          </button>
        ))}
      </div>

      <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 divide-y divide-slate-100 dark:divide-slate-800">
        {tasks.map((t) => (
          <div key={t.id} className="p-4 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-start gap-3">
              <button
                onClick={() => cycleStatus(t)}
                title="Státusz léptetése"
                className="mt-0.5 text-indigo-600 dark:text-indigo-400"
              >
                {t.status === "done" ? (
                  <CheckCircle2 className="w-5 h-5 text-emerald-500" />
                ) : t.status === "in_progress" ? (
                  <Clock className="w-5 h-5 text-amber-500" />
                ) : (
                  <Circle className="w-5 h-5 text-slate-400" />
                )}
              </button>
              <div>
                <div
                  className={`font-semibold text-sm ${
                    t.status === "done"
                      ? "line-through text-slate-400"
                      : "text-slate-900 dark:text-white"
                  }`}
                >
                  {t.title}
                </div>
                <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500 dark:text-slate-400 mt-1">
                  <span className="font-medium text-slate-700 dark:text-slate-300">{t.client_name}</span>
                  <span>• {CATEGORY_LABELS[t.category] || t.category}</span>
                  {t.due_date && <span>• Határidő: {t.due_date}</span>}
                  {t.visible_to_client && (
                    <span className="px-1.5 py-0.5 rounded bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 text-[10px]">
                      Portálon látható
                    </span>
                  )}
                </div>
              </div>
            </div>

            <div className="flex items-center gap-2">
              <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${PRIORITY_STYLE[t.priority]}`}>
                {t.priority === "high" ? "Sürgős" : t.priority === "low" ? "Alacsony" : "Normál"}
              </span>
              <button
                onClick={() => handleDelete(t.id)}
                className="p-1.5 text-slate-400 hover:text-red-500 rounded"
              >
                <Trash2 className="w-4 h-4" />
              </button>
            </div>
          </div>
        ))}
        {tasks.length === 0 && (
          <div className="p-8 text-center text-slate-500 dark:text-slate-400 text-sm">
            Nincs megjeleníthető feladat.
          </div>
        )}
      </div>
    </div>
  );
}
