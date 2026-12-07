"use client";

import React, { useEffect } from "react";
import { X } from "lucide-react";
import type { IncidentDetail } from "@/lib/types";

function resolveEvidenceRef(ref: string, incident: IncidentDetail): {
  title: string;
  kind: string;
  content: unknown;
} {
  const parts = ref.split(":");
  const kind = parts[0] || "evidence";

  if (kind === "log") {
    const idx = Number(parts[1]);
    const logsItem = incident.evidence.find((e) => e.kind === "logs");
    const entries = Array.isArray(logsItem?.payload?.entries)
      ? (logsItem?.payload?.entries as Array<Record<string, unknown>>)
      : [];
    const entry = Number.isInteger(idx) && entries[idx] ? entries[idx] : entries;
    return { title: `Log Evidence (${ref})`, kind: "log", content: entry };
  }

  if (kind === "metric") {
    const metricKey = parts[1];
    const metItem = incident.evidence.find((e) => e.kind === "metrics");
    const metricsObj = (metItem?.payload?.metrics as Record<string, unknown>) || {};
    const healthObj = (metItem?.payload?.health as Record<string, unknown>) || {};
    return {
      title: `Metric Snapshot (${metricKey || ref})`,
      kind: "metric",
      content: {
        metric: metricKey,
        value: metricsObj[metricKey] ?? healthObj[metricKey] ?? "N/A",
        full_metrics: metricsObj,
        health: healthObj,
      },
    };
  }

  if (kind === "deploy") {
    const depItem = incident.evidence.find((e) => e.kind === "deployments");
    return {
      title: `Deployment History (${parts[1] || ref})`,
      kind: "deployment",
      content: depItem?.payload?.commits ?? [],
    };
  }

  if (kind === "code") {
    const codeRun = incident.agent_runs.find((r) => r.agent_name === "code_investigation_agent");
    return {
      title: `Code Inspection (${parts.slice(1).join(":") || ref})`,
      kind: "code",
      content: codeRun?.output ?? incident.patches[0] ?? { ref },
    };
  }

  return { title: ref, kind: "raw", content: incident.evidence };
}

export function EvidenceDrawer({
  selectedRef,
  incident,
  onClose,
}: {
  selectedRef: string | null;
  incident: IncidentDetail;
  onClose: () => void;
}) {
  useEffect(() => {
    if (!selectedRef) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [selectedRef, onClose]);

  if (!selectedRef) return null;

  const resolved = resolveEvidenceRef(selectedRef, incident);

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-xs">
      <div
        role="dialog"
        aria-label={resolved.title}
        className="w-full max-w-lg bg-[#0d1016] border-l border-zinc-800 h-full flex flex-col shadow-2xl"
      >
        <div className="flex items-center justify-between px-5 py-4 border-b border-zinc-800">
          <div>
            <div className="text-[11px] font-mono uppercase text-blue-400">{resolved.kind}</div>
            <h3 className="text-sm font-semibold text-zinc-100">{resolved.title}</h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close evidence drawer"
            className="p-1.5 rounded-lg border border-zinc-800 hover:bg-zinc-800 text-zinc-400 hover:text-zinc-100"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="p-5 overflow-auto flex-1">
          <pre className="text-xs font-mono text-zinc-200 whitespace-pre-wrap leading-relaxed bg-zinc-950 border border-zinc-800 rounded-xl p-4">
            {JSON.stringify(resolved.content, null, 2)}
          </pre>
        </div>
      </div>
    </div>
  );
}
