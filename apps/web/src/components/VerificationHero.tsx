"use client";

import React, { useState } from "react";
import { ArrowRight, CheckCircle2, ChevronDown, ChevronRight, FlaskConical, Terminal, XCircle } from "lucide-react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { SandboxRunItem } from "@/lib/types";

function formatNumber(val: unknown): number | null {
  if (typeof val === "number" && Number.isFinite(val)) return val;
  return null;
}

function MetricDeltaRow({
  label,
  beforeDisplay,
  afterDisplay,
  deltaText,
  improved,
}: {
  label: string;
  beforeDisplay: string;
  afterDisplay: string;
  deltaText: string | null;
  improved: boolean | null;
}) {
  return (
    <div className="rounded-xl border border-zinc-800 bg-zinc-950/70 p-3 flex items-center justify-between gap-3">
      <div>
        <div className="text-xs text-zinc-400">{label}</div>
        <div className="mt-1 flex items-center gap-2 font-mono text-sm">
          <span className="text-zinc-300">{beforeDisplay}</span>
          <ArrowRight className="w-3.5 h-3.5 text-zinc-500" />
          <span className={improved === true ? "text-emerald-400 font-semibold" : "text-zinc-100 font-semibold"}>
            {afterDisplay}
          </span>
        </div>
      </div>
      {deltaText && (
        <span
          className={`px-2 py-0.5 rounded-md text-xs font-mono ${
            improved === true
              ? "bg-emerald-500/15 text-emerald-400"
              : improved === false
                ? "bg-rose-500/15 text-rose-400"
                : "bg-zinc-800 text-zinc-400"
          }`}
        >
          {deltaText}
        </span>
      )}
    </div>
  );
}

export function VerificationHero({ sandboxRun }: { sandboxRun: SandboxRunItem }) {
  const [showLogs, setShowLogs] = useState(false);

  const pre = sandboxRun.pre_health || {};
  const post = sandboxRun.post_health || {};

  const prePoolActive = formatNumber(pre.db_pool_active);
  const prePoolMax = formatNumber(pre.db_pool_max);
  const postPoolActive = formatNumber(post.db_pool_active);
  const postPoolMax = formatNumber(post.db_pool_max);

  const prePoolStr =
    prePoolActive !== null && prePoolMax !== null ? `${prePoolActive}/${prePoolMax}` : "N/A";
  const postPoolStr =
    postPoolActive !== null && postPoolMax !== null ? `${postPoolActive}/${postPoolMax}` : "N/A";
  const poolDelta =
    prePoolActive !== null && postPoolActive !== null ? postPoolActive - prePoolActive : null;

  const preCache = formatNumber(pre.export_cache_bytes);
  const postCache = formatNumber(post.export_cache_bytes);
  const preCacheStr = preCache !== null ? `${(preCache / 1_000_000).toFixed(2)} MB` : "N/A";
  const postCacheStr = postCache !== null ? `${(postCache / 1_000_000).toFixed(2)} MB` : "N/A";
  const cacheDelta = preCache !== null && postCache !== null ? postCache - preCache : null;

  const preErr = formatNumber(pre.error_rate_5xx);
  const postErr = formatNumber(post.error_rate_5xx);
  const preLat = formatNumber(pre.p99_latency_ms);
  const postLat = formatNumber(post.p99_latency_ms);

  const chartData = [
    {
      stage: "Before Fix",
      dbPool: prePoolActive ?? 0,
      cacheMb: preCache !== null ? Number((preCache / 1_000_000).toFixed(2)) : 0,
    },
    {
      stage: "After Fix",
      dbPool: postPoolActive ?? 0,
      cacheMb: postCache !== null ? Number((postCache / 1_000_000).toFixed(2)) : 0,
    },
  ];

  return (
    <section
      aria-label="Sandbox verification results"
      className={`rounded-xl border p-5 space-y-5 ${
        sandboxRun.recovery_verified
          ? "border-emerald-500/35 bg-gradient-to-b from-emerald-950/20 to-zinc-900/50"
          : "border-rose-500/35 bg-gradient-to-b from-rose-950/20 to-zinc-900/50"
      }`}
    >
      {/* Hero Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          {sandboxRun.recovery_verified ? (
            <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-lg bg-emerald-500/20 border border-emerald-500/40 text-emerald-300 text-sm font-semibold tracking-tight">
              <CheckCircle2 className="w-4 h-4" />
              RECOVERY VERIFIED
            </div>
          ) : (
            <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-lg bg-rose-500/20 border border-rose-500/40 text-rose-300 text-sm font-semibold tracking-tight">
              <XCircle className="w-4 h-4" />
              VERIFICATION FAILED
            </div>
          )}
          <div className="flex items-center gap-2 text-xs font-mono text-zinc-400">
            <FlaskConical className="w-3.5 h-3.5 text-zinc-400" />
            <span>{sandboxRun.execution_mode}</span>
            <span>•</span>
            <span>{sandboxRun.duration_ms} ms</span>
          </div>
        </div>

        <div className="flex items-center gap-2 text-xs font-mono">
          <span className="px-2.5 py-1 rounded-md bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
            {sandboxRun.tests_passed} passed
          </span>
          <span
            className={`px-2.5 py-1 rounded-md border ${
              sandboxRun.tests_failed > 0
                ? "bg-rose-500/15 text-rose-300 border-rose-500/30"
                : "bg-zinc-900 text-zinc-400 border-zinc-800"
            }`}
          >
            {sandboxRun.tests_failed} failed
          </span>
        </div>
      </div>

      {/* Before vs After Metrics + Chart */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
        <div className="lg:col-span-7 grid grid-cols-1 sm:grid-cols-2 gap-3">
          <MetricDeltaRow
            label="Service Status"
            beforeDisplay={String(pre.status ?? "N/A")}
            afterDisplay={String(post.status ?? "N/A")}
            deltaText={
              pre.status && post.status
                ? pre.status !== post.status
                  ? "restored"
                  : "unchanged"
                : null
            }
            improved={post.status === "healthy" ? true : null}
          />
          <MetricDeltaRow
            label="DB Connection Pool"
            beforeDisplay={prePoolStr}
            afterDisplay={postPoolStr}
            deltaText={poolDelta !== null ? `${poolDelta > 0 ? "+" : ""}${poolDelta}` : null}
            improved={poolDelta !== null ? poolDelta <= 0 && (postPoolActive ?? 0) < (postPoolMax ?? 1) : null}
          />
          <MetricDeltaRow
            label="Export Cache Memory"
            beforeDisplay={preCacheStr}
            afterDisplay={postCacheStr}
            deltaText={
              cacheDelta !== null
                ? `${cacheDelta > 0 ? "+" : ""}${(cacheDelta / 1_000_000).toFixed(2)} MB`
                : null
            }
            improved={cacheDelta !== null ? cacheDelta <= 0 : null}
          />
          <MetricDeltaRow
            label="5xx Rate / P99 Latency"
            beforeDisplay={
              preErr !== null || preLat !== null
                ? `${preErr ?? "N/A"} / ${preLat !== null ? `${preLat}ms` : "N/A"}`
                : "N/A"
            }
            afterDisplay={
              postErr !== null || postLat !== null
                ? `${postErr ?? "N/A"} / ${postLat !== null ? `${postLat}ms` : "N/A"}`
                : "N/A"
            }
            deltaText={null}
            improved={null}
          />
        </div>

        <div className="lg:col-span-5 rounded-xl border border-zinc-800 bg-zinc-950/70 p-3 flex flex-col justify-between">
          <div className="text-xs text-zinc-400 mb-2">Pre-Fix vs Post-Fix Resource Footprint</div>
          <div className="h-32 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={chartData} margin={{ top: 6, right: 12, left: -18, bottom: 0 }}>
                <CartesianGrid stroke="#27272a" strokeDasharray="3 3" />
                <XAxis dataKey="stage" stroke="#71717a" fontSize={11} />
                <YAxis stroke="#71717a" fontSize={11} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#09090b",
                    borderColor: "#27272a",
                    borderRadius: "8px",
                    fontSize: "12px",
                  }}
                />
                <Line
                  type="monotone"
                  dataKey="dbPool"
                  name="Active DB Conns"
                  stroke="#10b981"
                  strokeWidth={2}
                  dot={{ r: 4 }}
                />
                <Line
                  type="monotone"
                  dataKey="cacheMb"
                  name="Cache (MB)"
                  stroke="#3b82f6"
                  strokeWidth={2}
                  dot={{ r: 4 }}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Collapsible Pytest Stdout */}
      <div className="rounded-xl border border-zinc-800 bg-[#0d1016] overflow-hidden">
        <button
          type="button"
          onClick={() => setShowLogs((v) => !v)}
          className="w-full flex items-center justify-between px-3.5 py-2 text-xs font-mono text-zinc-300 hover:bg-zinc-900/60 transition"
        >
          <span className="inline-flex items-center gap-2">
            <Terminal className="w-3.5 h-3.5 text-zinc-400" />
            Sandbox Pytest Output (exit code {sandboxRun.exit_code})
          </span>
          {showLogs ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
        </button>
        {showLogs && (
          <pre className="p-3.5 border-t border-zinc-800 text-[11px] font-mono text-zinc-300 max-h-56 overflow-auto whitespace-pre-wrap">
            {sandboxRun.stdout || sandboxRun.stderr || "No output captured."}
          </pre>
        )}
      </div>
    </section>
  );
}
