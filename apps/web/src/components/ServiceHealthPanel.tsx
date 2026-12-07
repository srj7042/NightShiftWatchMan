"use client";

import React from "react";
import { Line, LineChart, ResponsiveContainer } from "recharts";
import type { OverviewData } from "@/lib/types";
import { MOCK_SECONDARY_SERVICES, type ServiceHealthRow } from "@/mocks/serviceHealth";

function statusDotClass(status: string): string {
  switch (status) {
    case "healthy":
      return "bg-emerald-400";
    case "degraded":
      return "bg-amber-400";
    case "critical":
    case "unreachable":
      return "bg-rose-500 animate-pulse";
    default:
      return "bg-zinc-500";
  }
}

export function ServiceHealthPanel({ overview }: { overview: OverviewData | null }) {
  const target = overview?.target_service;
  const liveRow: ServiceHealthRow = {
    name: target?.service || "target-service",
    status:
      target?.status === "healthy"
        ? "healthy"
        : target?.status === "degraded"
          ? "degraded"
          : "unreachable",
    latencySeries: [
      { t: 1, v: target?.db_pool_active ?? 0 },
      { t: 2, v: target?.db_pool_active ?? 0 },
      { t: 3, v: target?.db_pool_active ?? 0 },
      { t: 4, v: target?.db_pool_active ?? 0 },
    ],
    isMock: false,
  };

  const rows: ServiceHealthRow[] = [liveRow, ...MOCK_SECONDARY_SERVICES];

  return (
    <div className="rounded-xl border border-zinc-800 bg-zinc-900/40 p-4 space-y-3">
      <div className="flex items-center justify-between">
        <h2 className="text-xs font-mono uppercase tracking-wider text-zinc-400">
          Service Health
        </h2>
        <span className="text-[10px] font-mono text-zinc-500">live + sample</span>
      </div>
      <div className="space-y-2">
        {rows.map((svc) => (
          <div
            key={svc.name}
            className="flex items-center justify-between gap-2 rounded-lg border border-zinc-800/70 bg-zinc-950/60 px-3 py-2"
          >
            <div className="flex items-center gap-2 min-w-0">
              <span className={`w-2 h-2 rounded-full shrink-0 ${statusDotClass(svc.status)}`} />
              <span className="text-xs font-mono text-zinc-200 truncate">{svc.name}</span>
              {svc.isMock && (
                <span className="text-[10px] px-1.5 py-0.5 rounded bg-zinc-800 text-zinc-400 shrink-0">
                  sample data
                </span>
              )}
            </div>
            <div className="w-16 h-6 shrink-0">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={svc.latencySeries}>
                  <Line
                    type="monotone"
                    dataKey="v"
                    stroke={svc.status === "healthy" ? "#10b981" : "#f59e0b"}
                    strokeWidth={1.5}
                    dot={false}
                    isAnimationActive={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
