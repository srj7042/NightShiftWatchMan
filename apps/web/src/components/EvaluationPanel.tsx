"use client";

import React, { useState } from "react";
import { BarChart3, Play } from "lucide-react";
import type { EvaluationRunItem } from "@/lib/types";
import { api } from "@/lib/api";

export function EvaluationPanel({
  runs,
  onRefresh,
}: {
  runs: EvaluationRunItem[];
  onRefresh: () => Promise<void>;
}) {
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleRun() {
    setRunning(true);
    setError(null);
    try {
      await api.runEvaluation();
      await onRefresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Benchmark failed");
    } finally {
      setRunning(false);
    }
  }

  const latest = runs[0];

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between rounded-xl border border-slate-800 bg-slate-900/50 p-4">
        <div>
          <h2 className="text-base font-semibold text-slate-100 flex items-center gap-2">
            <BarChart3 className="w-4 h-4 text-sky-400" />
            10-Scenario Evaluation Benchmark
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Compares NightShiftWatchMan&apos;s evidence-backed + sandboxed workflow against a baseline
            single-prompt LLM log-explanation workflow.
          </p>
        </div>
        <button
          disabled={running}
          onClick={handleRun}
          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-xs font-semibold bg-sky-600 hover:bg-sky-500 disabled:opacity-50 text-white transition"
        >
          <Play className="w-3.5 h-3.5" />
          {running ? "Running Benchmark..." : "Run 10-Scenario Benchmark"}
        </button>
      </div>

      {error && <p className="text-xs text-rose-400">{error}</p>}

      {!latest ? (
        <div className="rounded-xl border border-slate-800 bg-slate-900/30 p-8 text-center text-sm text-slate-400">
          No evaluation runs recorded yet. Click &ldquo;Run 10-Scenario Benchmark&rdquo; to execute
          and store real measured results.
        </div>
      ) : (
        <div className="rounded-xl border border-slate-800 bg-slate-900/40 p-4 space-y-4">
          <div className="flex items-center justify-between text-xs font-mono text-slate-400">
            <span>
              Run: {latest.name} ({latest.total_scenarios} scenarios)
            </span>
            <span>{latest.created_at}</span>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-xs font-mono text-left">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="py-2 pr-4">Metric</th>
                  <th className="py-2 pr-4 text-sky-300">NightShiftWatchMan</th>
                  <th className="py-2 text-slate-400">Baseline LLM Log Explainer</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {Object.keys(latest.metrics).map((k) => (
                  <tr key={k}>
                    <td className="py-2 pr-4 text-slate-300">{k}</td>
                    <td className="py-2 pr-4 text-emerald-300 font-semibold">
                      {String(latest.metrics[k])}
                    </td>
                    <td className="py-2 text-slate-400">
                      {String(latest.baseline_metrics[k] ?? "N/A")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
