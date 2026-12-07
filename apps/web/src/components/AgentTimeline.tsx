"use client";

import React, { useState } from "react";
import { ChevronDown, ChevronRight, Clock } from "lucide-react";
import type { AgentRunItem } from "@/lib/types";

function summarizeAgentRun(run: AgentRunItem): string {
  const out = run.output || {};
  switch (run.agent_name) {
    case "detection_agent": {
      const signals = Array.isArray(out.signals) ? out.signals.length : 0;
      return `Detected ${String(out.fault_type ?? "anomaly")} (${signals} signal${signals === 1 ? "" : "s"})`;
    }
    case "log_investigation_agent": {
      const errCount = typeof out.error_count === "number" ? out.error_count : 0;
      const warnCount = typeof out.warn_count === "number" ? out.warn_count : 0;
      return `Inspected ${errCount} error log${errCount === 1 ? "" : "s"} and ${warnCount} warning${warnCount === 1 ? "" : "s"}`;
    }
    case "metrics_investigation_agent": {
      const anomalies = Array.isArray(out.anomalies) ? out.anomalies.length : 0;
      return `Evaluated telemetry metrics (${anomalies} anomal${anomalies === 1 ? "y" : "ies"})`;
    }
    case "code_investigation_agent": {
      const funcs = Array.isArray(out.suspect_functions) ? out.suspect_functions : [];
      const deploys = Array.isArray(out.recent_deployments) ? out.recent_deployments.length : 0;
      if (funcs.length > 0) {
        return `Inspected ${funcs.map((f) => `${String(f)}()`).join(", ")} and ${deploys} deploy(s)`;
      }
      return `Scanned allow-listed source files and ${deploys} recent deploy(s)`;
    }
    case "root_cause_analysis_agent": {
      const conf = typeof out.top_confidence === "number" ? `${Math.round(out.top_confidence * 100)}%` : "N/A";
      const escalated = Boolean(out.should_escalate);
      return escalated
        ? `Insufficient evidence (${conf} confidence) — escalated to human`
        : `Ranked root cause (${String(out.top_category ?? "unknown")}) at ${conf} confidence`;
    }
    case "repair_agent": {
      return `Generated minimal patch for ${String(out.target_file ?? "target file")}`;
    }
    case "verification_agent": {
      const passed = typeof out.tests_passed === "number" ? out.tests_passed : 0;
      const failed = typeof out.tests_failed === "number" ? out.tests_failed : 0;
      return `Executed ${passed + failed} sandbox test${passed + failed === 1 ? "" : "s"} (${passed} passed, ${failed} failed)`;
    }
    default:
      return `${run.agent_name} (${run.state})`;
  }
}

export function AgentTimeline({ runs }: { runs: AgentRunItem[] }) {
  const [expandedId, setExpandedId] = useState<string | null>(null);

  return (
    <div className="rounded-xl border border-zinc-800 bg-zinc-900/40 p-5">
      <h3 className="text-xs font-mono uppercase tracking-wider text-zinc-400 mb-4 flex items-center gap-2">
        <Clock className="w-3.5 h-3.5" />
        Agent Activity Timeline
      </h3>
      {runs.length === 0 ? (
        <p className="text-xs text-zinc-500">No agent activity recorded yet.</p>
      ) : (
        <ol className="relative border-l border-zinc-800 ml-2.5 space-y-3">
          {runs.map((run, idx) => {
            const isOpen = expandedId === run.id;
            const summary = summarizeAgentRun(run);
            const dotCls =
              run.status === "completed"
                ? "bg-emerald-400 border-emerald-500/40"
                : "bg-amber-400 border-amber-500/40";

            return (
              <li
                key={run.id}
                style={{ animationDelay: `${idx * 45}ms` }}
                className="ml-4 animate-fade-slide-in"
              >
                <span
                  className={`absolute -left-[5px] mt-1.5 w-2.5 h-2.5 rounded-full border-2 ${dotCls}`}
                />
                <div className="rounded-lg border border-zinc-800/80 bg-zinc-950/60 overflow-hidden">
                  <button
                    type="button"
                    onClick={() => setExpandedId(isOpen ? null : run.id)}
                    className="w-full text-left px-3 py-2 flex items-center justify-between gap-3 hover:bg-zinc-900/60 transition"
                  >
                    <div className="min-w-0">
                      <div className="text-xs font-medium text-zinc-100 truncate">{summary}</div>
                      <div className="text-[11px] font-mono text-zinc-500 mt-0.5">
                        {run.agent_name} • {run.duration_ms}ms •{" "}
                        {new Date(run.started_at).toLocaleTimeString()}
                      </div>
                    </div>
                    {isOpen ? (
                      <ChevronDown className="w-3.5 h-3.5 text-zinc-400 shrink-0" />
                    ) : (
                      <ChevronRight className="w-3.5 h-3.5 text-zinc-400 shrink-0" />
                    )}
                  </button>
                  {isOpen && (
                    <div className="px-3 pb-3 pt-1 border-t border-zinc-800/80">
                      <pre className="text-[11px] font-mono text-zinc-300 overflow-x-auto max-h-48">
                        {JSON.stringify(run.output, null, 2)}
                      </pre>
                    </div>
                  )}
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}
