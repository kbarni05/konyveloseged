import React, { useEffect, useState } from "react";
import { Navigate, NavLink, Outlet, Route, Routes, useNavigate } from "react-router-dom";
import {
  Building2,
  CalendarClock,
  CalendarDays,
  Download,
  FileText,
  FolderOpen,
  LayoutDashboard,
  LogOut,
} from "lucide-react";
import { api, clearToken } from "./api";
import { ThemeToggle } from "./ThemeContext";
import LoginPage from "./pages/LoginPage";
import DashboardPage from "./pages/DashboardPage";
import MonthlyClosingPage from "./pages/MonthlyClosingPage";
import TasksPage from "./pages/TasksPage";
import ClientsPage from "./pages/ClientsPage";
import InvoicesPage from "./pages/InvoicesPage";
import DocumentsPage from "./pages/DocumentsPage";
import RlbExportPage from "./pages/RlbExportPage";
import ClientPortalPage from "./pages/ClientPortalPage";

function ProtectedLayout() {
  const navigate = useNavigate();
  // A munkamenet HttpOnly sütiben van, ezért a böngésző nem tudja „csak úgy”
  // megnézni: a backendhez fordulunk. Amíg fut, semmit nem renderelünk, hogy ne
  // villanjon fel a login oldal egy érvényes munkamenetnél.
  const [session, setSession] = useState<"checking" | "ok" | "none">("checking");

  useEffect(() => {
    let alive = true;
    api
      .me()
      .then(() => alive && setSession("ok"))
      .catch(() => alive && setSession("none"));
    return () => {
      alive = false;
    };
  }, []);

  if (session === "checking") {
    return <div className="min-h-screen bg-slate-50" />;
  }
  if (session === "none") {
    return <Navigate to="/login" replace />;
  }

  const navItems = [
    { to: "/", label: "Vezérlőpult", icon: LayoutDashboard, end: true },
    { to: "/closing", label: "Havi zárás", icon: CalendarDays },
    { to: "/tasks", label: "Feladatok", icon: CalendarClock },
    { to: "/clients", label: "Ügyfelek & NAV", icon: Building2 },
    { to: "/invoices", label: "Számlák", icon: FileText },
    { to: "/documents", label: "Bizonylatok & Bank", icon: FolderOpen },
    { to: "/rlb-export", label: "RLB-60 Import / Export", icon: Download },
  ];

  const handleLogout = () => {
    // A sütit a backend törli; ha az hívás elbukik, a helyi állapot DB kerül.
    api.logout().catch(() => undefined);
    clearToken();
    navigate("/login");
  };

  return (
    <div className="min-h-screen flex bg-slate-50 dark:bg-slate-950 text-slate-900 dark:text-slate-100 transition-colors">
      <aside className="w-64 bg-slate-900 dark:bg-slate-900 border-r border-slate-800 text-slate-200 flex flex-col shrink-0">
        <div className="p-5 border-b border-slate-800 flex items-center gap-3">
          <div className="w-9 h-9 rounded-lg bg-indigo-600 text-white flex items-center justify-center">
            <Building2 className="w-5 h-5" />
          </div>
          <div>
            <h1 className="font-bold text-white leading-tight">KönyvelőSegéd</h1>
            <p className="text-[11px] text-slate-400">NAV 3.0 • RLB-60</p>
          </div>
        </div>

        <nav className="flex-1 p-3 space-y-1">
          {navItems.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition ${
                    isActive
                      ? "bg-indigo-600 text-white"
                      : "text-slate-300 hover:bg-slate-800 hover:text-white"
                  }`
                }
              >
                <Icon className="w-4 h-4" />
                {item.label}
              </NavLink>
            );
          })}
        </nav>

        <div className="p-3 border-t border-slate-800 space-y-1">
          <ThemeToggle />
          <button
            onClick={handleLogout}
            className="w-full flex items-center gap-3 px-3 py-2 rounded-lg text-sm text-slate-400 hover:text-white hover:bg-slate-800"
          >
            <LogOut className="w-4 h-4" /> Kijelentkezés
          </button>
        </div>
      </aside>

      <main className="flex-1 p-6 lg:p-8 overflow-y-auto">
        <div className="max-w-6xl mx-auto">
          <Outlet />
        </div>
      </main>
    </div>
  );
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/portal/:token" element={<ClientPortalPage />} />
      <Route element={<ProtectedLayout />}>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/closing" element={<MonthlyClosingPage />} />
        <Route path="/tasks" element={<TasksPage />} />
        <Route path="/clients" element={<ClientsPage />} />
        <Route path="/invoices" element={<InvoicesPage />} />
        <Route path="/documents" element={<DocumentsPage />} />
        <Route path="/rlb-export" element={<RlbExportPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
