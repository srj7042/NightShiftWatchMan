"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertOctagon,
  BarChart3,
  CheckCircle2,
  ChevronDown,
  Flame,
  LogOut,
  RefreshCw,
  ScrollText,
  Shield,
  TerminalSquare,
} from "lucide-react";
import { api } from "@/lib/api";
import type {
  AuditEventItem,
  EvaluationRunItem,
  IncidentDetail,
  IncidentSummary,
  OverviewData,
  ScenarioItem,
} from "@/lib/types";
import { EvaluationPanel } from "@/components/EvaluationPanel";
import { IncidentWorkspace } from "@/components/IncidentWorkspace";
import { ServiceHealthPanel } from "@/components/ServiceHealthPanel";

type Tab = "incidents" | "logs" | "audit" | "evaluation";
type StatFilter = "all" | "active" | "awaiting" | "escalated" | "approved";

export default function HomePage() {
  const [user, setUser] = useState<{ username: string; role: string } | null>(null);
  const [checkingAuth, setCheckingAuth] = useState(true);
  const [username, setUsername] = useState("sre-admin");
  const [password, setPassword] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);

  const [tab, setTab] = useState<Tab>("incidents");
  const [stateFilter, setStateFilter] = useState<StatFilter>("all");
  const [overview, setOverview] = useState<OverviewData | null>(null);
  const [scenarios, setScenarios] = useState<ScenarioItem[]>([]);
  const [selectedScenario, setSelectedScenario] = useState("");
  const [demoMenuOpen, setDemoMenuOpen] = useState(false);
  const demoMenuRef = useRef<HTMLDivElement | null>(null);
  const [injecting, setInjecting] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  const [incidents, setIncidents] = useState<IncidentSummary[]>([]);
  const [selectedIncidentId, setSelectedIncidentId] = useState<string | null>(null);
  const [incidentDetail, setIncidentDetail] = useState<IncidentDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);

  const [logs, setLogs] = useState<Array<Record<string, unknown>>>([]);
  const [logSearch, setLogSearch] = useState("");
  const [logLevel, setLogLevel] = useState("");
  const [auditEvents, setAuditEvents] = useState<AuditEventItem[]>([]);
  const [evaluations, setEvaluations] = useState<EvaluationRunItem[]>([]);
  const [bannerError, setBannerError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    try {
      const [ov, sc, incs, evs] = await Promise.all([
        api.overview(),
        api.scenarios(),
        api.incidents(),
        api.evaluations(),
      ]);
      setOverview(ov);
      setScenarios(sc.scenarios);
      if (sc.scenarios.length > 0 && !selectedScenario) {
        setSelectedScenario(sc.scenarios[0].id);
      }
      setIncidents(incs);
      setEvaluations(evs);
      if (incs.length > 0 && !selectedIncidentId) {
        setSelectedIncidentId(incs[0].id);
      }
    } catch (e) {
      setBannerError(e instanceof Error ? e.message : "Failed to load dashboard data");
    }
  }, [selectedIncidentId, selectedScenario]);

  useEffect(() => {
    api
      .me()
      .then((u) => setUser(u))
      .catch(() => setUser(null))
      .finally(() => setCheckingAuth(false));
  }, []);

  useEffect(() => {
    if (user) {
      void loadAll();
    }
  }, [user, loadAll]);

  // Close Demo controls on outside click or Escape
  useEffect(() => {
    if (!demoMenuOpen) return;
    const onMouseDown = (e: MouseEvent) => {
      if (demoMenuRef.current && !demoMenuRef.current.contains(e.target as Node)) {
        setDemoMenuOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setDemoMenuOpen(false);
    };
    document.addEventListener("mousedown", onMouseDown);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onMouseDown);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [demoMenuOpen]);

  // Auto-refresh dashboard every 8s while background watcher is active
  useEffect(() => {
    if (!user || !overview?.autonomy?.watcher_enabled) return;
    const timer = setInterval(() => {
      void loadAll();
    }, 8000);
    return () => clearInterval(timer);
  }, [user, overview?.autonomy?.watcher_enabled, loadAll]);

  useEffect(() => {
    if (user && selectedIncidentId) {
      setLoadingDetail(true);
      api
        .incidentDetail(selectedIncidentId)
        .then(setIncidentDetail)
        .catch(() => setIncidentDetail(null))
        .finally(() => setLoadingDetail(false));
    }
  }, [user, selectedIncidentId]);

  useEffect(() => {
    if (!user) return;
    if (tab === "logs") {
      api.logs(logLevel || undefined, logSearch || undefined).then(setLogs).catch(() => {});
    } else if (tab === "audit") {
      api.audit().then(setAuditEvents).catch(() => {});
    }
  }, [user, tab, logLevel, logSearch]);

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    setAuthError(null);
    try {
      const res = await api.login(username, password);
      setUser({ username: res.username, role: res.role });
      setPassword("");
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Sign-in failed");
    }
  }

  async function handleLogout() {
    await api.logout();
    setUser(null);
    setIncidentDetail(null);
  }

  async function handleInject() {
    if (!selectedScenario) return;
    setInjecting(true);
    setBannerError(null);
    try {
      const res = await api.injectIncident(selectedScenario, true);
      setDemoMenuOpen(false);
      await loadAll();
      if (res.incident_id) {
        setSelectedIncidentId(res.incident_id);
        const detail = await api.incidentDetail(res.incident_id);
        setIncidentDetail(detail);
        setTab("incidents");
      } else {
        setBannerError("Scenario evaluated as nominal — no incident created.");
      }
    } catch (e) {
      setBannerError(e instanceof Error ? e.message : "Failed to inject incident");
    } finally {
      setInjecting(false);
    }
  }

  if (checkingAuth) {
    return (
      <div className="min-h-screen flex items-center justify-center text-sm font-mono text-zinc-400">
        Initializing NightShiftWatchMan Command Center...
      </div>
    );
  }

  if (!user) {
    return (
      <div className="min-h-screen flex items-center justify-center p-4 bg-[#0a0c10]">
        <form
          onSubmit={handleLogin}
          className="w-full max-w-sm rounded-xl border border-zinc-800 bg-zinc-900/70 p-6 space-y-4 shadow-2xl"
        >
          <div className="flex items-center gap-2.5">
            <Shield className="w-6 h-6 text-blue-400" />
            <div>
              <h1 className="text-lg font-semibold text-zinc-100">NightShiftWatchMan</h1>
              <p className="text-xs text-zinc-400">Autonomous SRE Command Center</p>
            </div>
          </div>
          <div className="space-y-1.5">
            <label className="block text-xs font-medium text-zinc-400">Operator Username</label>
            <input
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-2 text-sm text-zinc-100 focus:outline-none focus:border-blue-500"
              required
            />
          </div>
          <div className="space-y-1.5">
            <label className="block text-xs font-medium text-zinc-400">Password</label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-2 text-sm text-zinc-100 focus:outline-none focus:border-blue-500"
              required
            />
          </div>
          {authError && <p className="text-xs text-rose-400">{authError}</p>}
          <button
            type="submit"
            className="w-full rounded-lg bg-blue-600 hover:bg-blue-500 py-2 text-sm font-semibold text-white transition"
          >
            Sign In
          </button>
        </form>
      </div>
    );
  }

  const targetStatus = overview?.target_service?.status ?? "checking";
  const targetHealthy = targetStatus === "healthy";

  return (
    <div className="min-h-screen flex flex-col bg-[#0a0c10]">
      {/* Decluttered Header */}
      <header className="relative z-30 border-b border-zinc-800 bg-[#0d1016]/90 backdrop-blur px-6 py-3 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <Shield className="w-5 h-5 text-blue-400" />
          <span className="font-semibold tracking-tight text-zinc-100">NightShiftWatchMan</span>
          <span className="inline-flex items-center gap-1.5 text-xs font-mono px-2.5 py-1 rounded-lg border border-zinc-800 bg-zinc-900 text-zinc-300">
            <span
              className={`w-2 h-2 rounded-full ${
                targetHealthy ? "bg-emerald-400" : "bg-amber-400 animate-pulse"
              }`}
            />
            {overview?.target_service?.service || "target"}: {targetStatus}
          </span>
          {overview?.autonomy && (
            <span
              className={`inline-flex items-center gap-1.5 text-xs font-mono px-2.5 py-1 rounded-lg border ${
                overview.autonomy.auto_remediate_enabled
                  ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                  : "border-zinc-800 bg-zinc-900 text-zinc-400"
              }`}
            >
              {overview.autonomy.auto_remediate_enabled
                ? "3 AM Auto-Ship: ON"
                : "3 AM Auto-Ship: OFF"}
            </span>
          )}
        </div>

        <div className="flex items-center gap-2 relative">
          {/* Demo Controls Dropdown */}
          <div ref={demoMenuRef} className="relative">
            <button
              type="button"
              onClick={() => setDemoMenuOpen((v) => !v)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border border-zinc-700 bg-transparent hover:bg-zinc-800 text-zinc-200 transition"
            >
              <Flame className="w-3.5 h-3.5 text-rose-400" />
              Demo controls
              <ChevronDown className="w-3.5 h-3.5 text-zinc-400" />
            </button>

            {demoMenuOpen && (
              <div className="absolute right-0 mt-2 w-80 rounded-xl border border-zinc-800 bg-[#0d1016] p-3.5 shadow-2xl z-40 space-y-3">
                <div className="space-y-2 border-b border-zinc-800 pb-3">
                  <div className="text-xs font-medium text-zinc-300">Autonomous 3 AM Mode</div>
                  <label className="flex items-center justify-between text-xs text-zinc-300 cursor-pointer">
                    <span>Background Watcher</span>
                    <input
                      type="checkbox"
                      checked={Boolean(overview?.autonomy?.watcher_enabled)}
                      onChange={async (e) => {
                        try {
                          setBannerError(null);
                          await api.setAutonomy({ watcher_enabled: e.target.checked });
                          await loadAll();
                        } catch (err) {
                          setBannerError(err instanceof Error ? err.message : "Failed to update watcher");
                        }
                      }}
                      className="accent-blue-500"
                    />
                  </label>
                  <label className="flex items-center justify-between text-xs text-zinc-300 cursor-pointer">
                    <span>Auto-Ship Verified Fixes (≥85% conf)</span>
                    <input
                      type="checkbox"
                      checked={Boolean(overview?.autonomy?.auto_remediate_enabled)}
                      onChange={async (e) => {
                        try {
                          setBannerError(null);
                          await api.setAutonomy({ auto_remediate_enabled: e.target.checked });
                          await loadAll();
                        } catch (err) {
                          setBannerError(err instanceof Error ? err.message : "Failed to update auto-ship");
                        }
                      }}
                      className="accent-emerald-500"
                    />
                  </label>
                </div>

                <div className="text-xs font-medium text-zinc-300">Inject Deterministic Incident</div>
                <select
                  aria-label="Select scenario"
                  value={selectedScenario}
                  onChange={(e) => setSelectedScenario(e.target.value)}
                  className="w-full rounded-lg border border-zinc-700 bg-zinc-950 px-2.5 py-2 text-xs text-zinc-200 focus:outline-none focus:border-blue-500"
                >
                  {scenarios.map((s) => (
                    <option key={s.id} value={s.id}>
                      [{s.severity.toUpperCase()}] {s.title}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  disabled={injecting || !selectedScenario}
                  onClick={handleInject}
                  className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white transition"
                >
                  <Flame className="w-3.5 h-3.5" />
                  {injecting ? "Investigating..." : "Inject Incident"}
                </button>
              </div>
            )}
          </div>

          <button
            type="button"
            disabled={refreshing}
            onClick={async () => {
              setRefreshing(true);
              setBannerError(null);
              try {
                await loadAll();
                if (selectedIncidentId) {
                  setIncidentDetail(await api.incidentDetail(selectedIncidentId));
                }
                if (tab === "logs") {
                  setLogs(await api.logs(logLevel || undefined, logSearch || undefined));
                } else if (tab === "audit") {
                  setAuditEvents(await api.audit());
                }
              } catch (err) {
                setBannerError(err instanceof Error ? err.message : "Refresh failed");
              } finally {
                setRefreshing(false);
              }
            }}
            title="Refresh"
            aria-label="Refresh dashboard"
            className="p-1.5 rounded-lg border border-zinc-800 bg-zinc-900 hover:bg-zinc-800 disabled:opacity-60 text-zinc-300 transition"
          >
            <RefreshCw className={`w-4 h-4 ${refreshing ? "animate-spin text-blue-400" : ""}`} />
          </button>
          <button
            type="button"
            onClick={handleLogout}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-zinc-800 bg-zinc-900 hover:bg-zinc-800 text-xs text-zinc-300 transition"
          >
            <LogOut className="w-3.5 h-3.5" />
            {user.username}
          </button>
        </div>
      </header>

      {bannerError && (
        <div className="bg-rose-950/60 border-b border-rose-500/40 px-6 py-2 text-xs text-rose-200">
          {bannerError}
        </div>
      )}

      {/* Slim Stat Strip (clickable filters) */}
      <section className="px-6 py-2.5 border-b border-zinc-800/80 bg-[#0b0d12] flex flex-wrap items-center gap-x-3 gap-y-2 text-xs">
        {[
          {
            key: "active" as const,
            label: "Active",
            value: overview?.active_incidents ?? 0,
            color: "text-rose-400",
          },
          {
            key: "awaiting" as const,
            label: "Awaiting Approval",
            value: overview?.awaiting_approval ?? 0,
            color: "text-amber-400",
          },
          {
            key: "escalated" as const,
            label: "Escalated",
            value: overview?.escalated_incidents ?? 0,
            color: "text-amber-300",
          },
          {
            key: "approved" as const,
            label: "Approved",
            value: overview?.approved_incidents ?? 0,
            color: "text-emerald-400",
          },
        ].map((item) => {
          const isSelected = stateFilter === item.key;
          return (
            <button
              key={item.key}
              type="button"
              onClick={() => {
                setStateFilter((prev) => (prev === item.key ? "all" : item.key));
                setTab("incidents");
              }}
              className={`inline-flex items-center gap-2 px-2.5 py-1 rounded-lg border transition ${
                isSelected
                  ? "border-blue-500/60 bg-blue-500/10"
                  : "border-transparent hover:border-zinc-800 hover:bg-zinc-900/60"
              }`}
            >
              <span className="text-zinc-400">{item.label}</span>
              <span className={`font-mono font-semibold ${item.color}`}>{item.value}</span>
            </button>
          );
        })}

        <div className="flex items-center gap-2 px-2 py-1">
          <span className="text-zinc-400">MTTR</span>
          <span className="font-mono font-semibold text-zinc-200">
            {overview?.mttr_seconds != null ? `${overview.mttr_seconds}s` : "N/A"}
          </span>
        </div>
        <div className="flex items-center gap-2 px-2 py-1">
          <span className="text-zinc-400">DB Pool</span>
          <span className="font-mono font-semibold text-zinc-200">
            {overview?.target_service?.db_pool_active != null &&
            overview?.target_service?.db_pool_max != null
              ? `${overview.target_service.db_pool_active}/${overview.target_service.db_pool_max}`
              : "N/A"}
          </span>
        </div>
        {stateFilter !== "all" && (
          <button
            type="button"
            onClick={() => setStateFilter("all")}
            className="ml-auto text-[11px] font-mono text-blue-400 hover:text-blue-300"
          >
            Clear filter ({stateFilter})
          </button>
        )}
      </section>

      {/* Navigation Tabs */}
      <nav className="flex items-center gap-1 px-6 pt-2.5 border-b border-zinc-800 bg-[#0a0c10]">
        {[
          { id: "incidents", label: "Incidents & Investigation", icon: AlertOctagon },
          { id: "logs", label: "Log Explorer", icon: TerminalSquare },
          { id: "audit", label: "Audit Trail", icon: ScrollText },
          { id: "evaluation", label: "Evaluation Benchmark", icon: BarChart3 },
        ].map((t) => {
          const Icon = t.icon;
          const active = tab === t.id;
          return (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id as Tab)}
              className={`inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-medium border-b-2 transition ${
                active
                  ? "border-blue-500 text-blue-400"
                  : "border-transparent text-zinc-400 hover:text-zinc-200"
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              {t.label}
            </button>
          );
        })}
      </nav>

      {/* Main Workspace */}
      <main className="flex-1 p-6">
        {tab === "incidents" && (
          <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
            {/* Left Column: Service Health + Incident List */}
            <div className="xl:col-span-4 space-y-6">
              <ServiceHealthPanel overview={overview} />

              <div className="space-y-2.5">
                <div className="flex items-center justify-between text-xs font-mono uppercase tracking-wider text-zinc-400">
                  <span>
                    Incidents (
                    {
                      incidents.filter((inc) => {
                        if (stateFilter === "active")
                          return !["APPROVED", "AUTO_APPROVED", "REJECTED", "FAILED"].includes(inc.state);
                        if (stateFilter === "awaiting") return inc.state === "AWAITING_APPROVAL";
                        if (stateFilter === "escalated") return inc.state === "ESCALATED_NEEDS_HUMAN";
                        if (stateFilter === "approved")
                          return inc.state === "APPROVED" || inc.state === "AUTO_APPROVED";
                        return true;
                      }).length
                    }
                    )
                  </span>
                  {stateFilter !== "all" && (
                    <span className="text-[10px] text-blue-400">{stateFilter}</span>
                  )}
                </div>
                {incidents.length === 0 ? (
                  <div className="rounded-xl border border-zinc-800 bg-zinc-900/30 p-6 text-center space-y-2">
                    <CheckCircle2 className="w-6 h-6 text-emerald-400 mx-auto" />
                    <div className="text-sm font-medium text-zinc-200">All systems healthy</div>
                    <p className="text-xs text-zinc-400">
                      Use Demo controls in the top bar to inject a deterministic incident.
                    </p>
                  </div>
                ) : (
                  incidents
                    .filter((inc) => {
                      if (stateFilter === "active")
                        return !["APPROVED", "AUTO_APPROVED", "REJECTED", "FAILED"].includes(inc.state);
                      if (stateFilter === "awaiting") return inc.state === "AWAITING_APPROVAL";
                      if (stateFilter === "escalated") return inc.state === "ESCALATED_NEEDS_HUMAN";
                      if (stateFilter === "approved")
                        return inc.state === "APPROVED" || inc.state === "AUTO_APPROVED";
                      return true;
                    })
                    .map((inc) => {
                    const isActive = !["APPROVED", "AUTO_APPROVED", "REJECTED", "FAILED"].includes(inc.state);
                    const isSelected = selectedIncidentId === inc.id;
                    return (
                      <button
                        key={inc.id}
                        type="button"
                        onClick={() => setSelectedIncidentId(inc.id)}
                        className={`w-full text-left rounded-xl border p-3.5 transition ${
                          isSelected
                            ? "border-blue-500/60 bg-blue-950/20"
                            : "border-zinc-800 bg-zinc-900/40 hover:border-zinc-700"
                        }`}
                      >
                        <div className="flex items-center justify-between text-[11px] font-mono">
                          <span className="inline-flex items-center gap-1.5 text-zinc-400">
                            {isActive && (
                              <span className="w-2 h-2 rounded-full bg-rose-500 animate-pulse" />
                            )}
                            {inc.id}
                          </span>
                          <span
                            className={`px-1.5 py-0.5 rounded text-[10px] ${
                              inc.state === "APPROVED" || inc.state === "AUTO_APPROVED"
                                ? "bg-emerald-500/15 text-emerald-400"
                                : inc.state === "AWAITING_APPROVAL" ||
                                    inc.state === "ESCALATED_NEEDS_HUMAN"
                                  ? "bg-amber-500/15 text-amber-300"
                                  : "bg-zinc-800 text-zinc-300"
                            }`}
                          >
                            {inc.state}
                          </span>
                        </div>
                        <div className="mt-1.5 text-sm font-medium text-zinc-100 line-clamp-1">
                          {inc.title}
                        </div>
                        <div className="mt-1 flex items-center gap-2 text-[11px] font-mono text-zinc-400">
                          <span>{inc.severity.toUpperCase()}</span>
                          <span>•</span>
                          <span>{inc.service}</span>
                        </div>
                      </button>
                    );
                  })
                )}
              </div>
            </div>

            {/* Right Column: Incident Investigation Workspace */}
            <div className="xl:col-span-8">
              {loadingDetail ? (
                <div className="space-y-4 animate-pulse">
                  <div className="h-16 rounded-xl bg-zinc-900 border border-zinc-800" />
                  <div className="h-44 rounded-xl bg-zinc-900 border border-zinc-800" />
                  <div className="h-32 rounded-xl bg-zinc-900 border border-zinc-800" />
                </div>
              ) : incidentDetail ? (
                <IncidentWorkspace
                  incident={incidentDetail}
                  onActionComplete={async () => {
                    await loadAll();
                    if (selectedIncidentId) {
                      setIncidentDetail(await api.incidentDetail(selectedIncidentId));
                    }
                  }}
                />
              ) : (
                <div className="rounded-xl border border-zinc-800 bg-zinc-900/30 p-10 text-center space-y-2">
                  <CheckCircle2 className="w-7 h-7 text-emerald-400 mx-auto" />
                  <div className="text-sm font-medium text-zinc-200">All systems healthy</div>
                  <p className="text-xs text-zinc-400">
                    Select an incident or use Demo controls to inspect live AI investigation.
                  </p>
                </div>
              )}
            </div>
          </div>
        )}

        {tab === "logs" && (
          <div className="space-y-4">
            <div className="flex flex-wrap gap-2">
              <input
                type="text"
                value={logSearch}
                onChange={(e) => setLogSearch(e.target.value)}
                placeholder="Search structured logs..."
                className="rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-1.5 text-xs font-mono text-zinc-200 w-72 focus:outline-none focus:border-blue-500"
              />
              <select
                value={logLevel}
                onChange={(e) => setLogLevel(e.target.value)}
                className="rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-1.5 text-xs font-mono text-zinc-200"
              >
                <option value="">All Levels</option>
                <option value="ERROR">ERROR</option>
                <option value="WARN">WARN</option>
                <option value="INFO">INFO</option>
              </select>
            </div>
            <div className="rounded-xl border border-zinc-800 bg-[#0d1016] p-3 font-mono text-xs space-y-1.5 max-h-[600px] overflow-auto">
              {logs.length === 0 ? (
                <div className="text-zinc-500 p-4">No structured logs matching filter.</div>
              ) : (
                logs.map((l, idx) => (
                  <div key={idx} className="border-b border-zinc-800/60 pb-1 text-zinc-300">
                    <span className="text-blue-400 mr-2">[{String(l.incident_id)}]</span>
                    <span>{JSON.stringify(l)}</span>
                  </div>
                ))
              )}
            </div>
          </div>
        )}

        {tab === "audit" && (
          <div className="rounded-xl border border-zinc-800 bg-zinc-900/40 overflow-hidden">
            <table className="w-full text-xs font-mono text-left">
              <thead className="bg-zinc-900 border-b border-zinc-800 text-zinc-400">
                <tr>
                  <th className="p-3">Timestamp</th>
                  <th className="p-3">Actor</th>
                  <th className="p-3">Action</th>
                  <th className="p-3">Incident</th>
                  <th className="p-3">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-800/70">
                {auditEvents.map((a) => (
                  <tr key={a.id}>
                    <td className="p-3 text-zinc-400 whitespace-nowrap">{a.created_at}</td>
                    <td className="p-3 text-blue-300">{a.actor}</td>
                    <td className="p-3 text-zinc-200">{a.action}</td>
                    <td className="p-3 text-zinc-400">{a.incident_id || "—"}</td>
                    <td className="p-3 text-zinc-400">{JSON.stringify(a.details)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {tab === "evaluation" && (
          <EvaluationPanel runs={evaluations} onRefresh={loadAll} />
        )}
      </main>
    </div>
  );
}
