"use client";

import React, { useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import type { HypothesisItem } from "@/lib/types";

function ConfidenceRing({ value }: { value: number }) {
  const pct = Math.max(0, Math.min(100, Math.round(value * 100)));
  const radius = 20;
  const circumference = 2 * Math.PI * radius;
  const offset = circumference - (pct / 100) * circumference;
  const strokeColor = pct >= 70 ? "#10b981" : pct >= 50 ? "#f59e0b" : "#ef4444";

  return (
    <div className="relative w-14 h-14 flex items-center justify-center shrink-0">
      <svg className="w-14 h-14 -rotate-90" viewBox="0 0 48 48">
        <circle cx="24" cy="24" r={radius} fill="none" stroke="#27272a" strokeWidth="4" />
        <circle
          cx="24"
          cy="24"
          r={radius}
          fill="none"
          stroke={strokeColor}
          strokeWidth="4"
          strokeDasharray={circumference}
          strokeDashoffset={offset}
          strokeLinecap="round"
        />
      </svg>
      <span className="absolute text-xs font-mono font-semibold text-zinc-100">{pct}%</span>
    </div>
  );
}

export function RootCauseCard({
  hypotheses,
  onSelectEvidence,
}: {
  hypotheses: HypothesisItem[];
  onSelectEvidence: (ref: string) => void;
}) {
  const [evidenceOpen, setEvidenceOpen] = useState(false);
  const [secondaryOpen, setSecondaryOpen] = useState<Record<string, boolean>>({});

  if (hypotheses.length === 0) {
    return (
      <div className="rounded-xl border border-zinc-800 bg-zinc-900/40 p-5 text-sm text-zinc-500">
        No root-cause hypotheses recorded yet.
      </div>
    );
  }

  const primary = hypotheses[0];
  const secondary = hypotheses.slice(1);

  return (
    <div className="rounded-xl border border-zinc-800 bg-zinc-900/40 p-5 space-y-4">
      <div className="flex items-start justify-between gap-4">
        <div className="space-y-1.5 min-w-0">
          <div className="flex items-center gap-2 text-xs font-mono text-zinc-400">
            <span className="uppercase tracking-wider">Primary Root Cause</span>
            <span>•</span>
            <span className="px-2 py-0.5 rounded bg-zinc-800 text-zinc-200">{primary.category}</span>
          </div>
          <h3 className="text-base font-semibold text-zinc-100">{primary.title}</h3>
          <p className="text-sm text-zinc-300 leading-relaxed">{primary.reasoning}</p>
        </div>
        <ConfidenceRing value={primary.confidence} />
      </div>

      {primary.missing_evidence.length > 0 && (
        <div className="rounded-lg border border-amber-500/30 bg-amber-950/25 px-3.5 py-2.5 text-xs text-amber-200">
          <span className="font-semibold">Missing Evidence: </span>
          {primary.missing_evidence.join(" • ")}
        </div>
      )}

      {/* Collapsible Evidence (N) Accordion */}
      <div className="rounded-lg border border-zinc-800 bg-zinc-950/60 overflow-hidden">
        <button
          type="button"
          onClick={() => setEvidenceOpen((v) => !v)}
          className="w-full flex items-center justify-between px-3.5 py-2 text-xs font-medium text-zinc-300 hover:bg-zinc-900/60 transition"
        >
          <span>Evidence ({primary.evidence_refs.length})</span>
          {evidenceOpen ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
        </button>
        {evidenceOpen && (
          <div className="px-3.5 pb-3 pt-1 flex flex-wrap gap-2 border-t border-zinc-800/80">
            {primary.evidence_refs.map((ref) => (
              <button
                key={ref}
                type="button"
                onClick={() => onSelectEvidence(ref)}
                className="text-xs font-mono px-2.5 py-1 rounded-md border border-blue-500/30 bg-blue-500/10 hover:bg-blue-500/20 text-blue-300 transition"
              >
                {ref}
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Collapsed Hypotheses #2 and #3 */}
      {secondary.length > 0 && (
        <div className="space-y-2 pt-1">
          {secondary.map((h) => {
            const isOpen = Boolean(secondaryOpen[h.id]);
            return (
              <div
                key={h.id}
                className="rounded-lg border border-zinc-800/80 bg-zinc-950/40 overflow-hidden"
              >
                <button
                  type="button"
                  onClick={() =>
                    setSecondaryOpen((prev) => ({ ...prev, [h.id]: !prev[h.id] }))
                  }
                  className="w-full flex items-center justify-between px-3.5 py-2 text-xs text-zinc-300 hover:bg-zinc-900/50 transition"
                >
                  <span className="truncate font-medium">
                    #{h.rank} {h.title}
                  </span>
                  <div className="flex items-center gap-2 shrink-0 font-mono">
                    <span className="text-zinc-400">{Math.round(h.confidence * 100)}%</span>
                    {isOpen ? (
                      <ChevronDown className="w-3.5 h-3.5" />
                    ) : (
                      <ChevronRight className="w-3.5 h-3.5" />
                    )}
                  </div>
                </button>
                {isOpen && (
                  <div className="px-3.5 pb-3 pt-1 border-t border-zinc-800/80 text-xs text-zinc-400 space-y-2">
                    <p>{h.reasoning}</p>
                    <div className="flex flex-wrap gap-1.5">
                      {h.evidence_refs.map((ref) => (
                        <button
                          key={ref}
                          type="button"
                          onClick={() => onSelectEvidence(ref)}
                          className="text-[11px] font-mono px-2 py-0.5 rounded bg-blue-500/10 text-blue-300 hover:bg-blue-500/20"
                        >
                          {ref}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
