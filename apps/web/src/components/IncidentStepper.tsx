"use client";

import React from "react";
import { AlertTriangle, Check, X } from "lucide-react";

const LIFECYCLE_STEPS = [
  { key: "detected", label: "Detected" },
  { key: "investigated", label: "Investigated" },
  { key: "patch_proposed", label: "Patch proposed" },
  { key: "verified", label: "Verified in sandbox" },
  { key: "approved", label: "Approved" },
  { key: "deployed", label: "Deployed" },
] as const;

function deriveStepIndex(state: string): {
  currentIdx: number;
  allCompletedBefore: number;
  isEscalated: boolean;
  isRejected: boolean;
  isFailed: boolean;
} {
  switch (state) {
    case "DETECTED":
      return { currentIdx: 0, allCompletedBefore: 0, isEscalated: false, isRejected: false, isFailed: false };
    case "COLLECTING_EVIDENCE":
    case "INVESTIGATING_LOGS":
    case "INVESTIGATING_METRICS":
    case "INVESTIGATING_CODE":
    case "ANALYZING_ROOT_CAUSE":
      return { currentIdx: 1, allCompletedBefore: 1, isEscalated: false, isRejected: false, isFailed: false };
    case "GENERATING_PATCH":
      return { currentIdx: 2, allCompletedBefore: 2, isEscalated: false, isRejected: false, isFailed: false };
    case "TESTING_IN_SANDBOX":
    case "VERIFYING_RECOVERY":
      return { currentIdx: 3, allCompletedBefore: 3, isEscalated: false, isRejected: false, isFailed: false };
    case "AWAITING_APPROVAL":
      // Detection, Investigation, Patch, Sandbox Verification are complete; waiting on Approved
      return { currentIdx: 4, allCompletedBefore: 4, isEscalated: false, isRejected: false, isFailed: false };
    case "APPROVED":
    case "AUTO_APPROVED":
      // Approved is done; Deployed is next (or completed in sandbox)
      return { currentIdx: 5, allCompletedBefore: 5, isEscalated: false, isRejected: false, isFailed: false };
    case "ESCALATED_NEEDS_HUMAN":
      return { currentIdx: 1, allCompletedBefore: 1, isEscalated: true, isRejected: false, isFailed: false };
    case "REJECTED":
      return { currentIdx: 4, allCompletedBefore: 4, isEscalated: false, isRejected: true, isFailed: false };
    case "FAILED":
      return { currentIdx: 1, allCompletedBefore: 1, isEscalated: false, isRejected: false, isFailed: true };
    default:
      return { currentIdx: 0, allCompletedBefore: 0, isEscalated: false, isRejected: false, isFailed: false };
  }
}

export function IncidentStepper({ state }: { state: string }) {
  const { currentIdx, allCompletedBefore, isEscalated, isRejected, isFailed } =
    deriveStepIndex(state);

  return (
    <div
      aria-label="Incident lifecycle progress"
      className="rounded-xl border border-zinc-800 bg-zinc-900/50 px-4 py-3.5"
    >
      <div className="flex items-center justify-between gap-2 overflow-x-auto">
        {LIFECYCLE_STEPS.map((step, idx) => {
          const isCompleted = idx < allCompletedBefore;
          const isCurrent = idx === currentIdx && !isCompleted;
          const isErrorNode = isCurrent && (isRejected || isFailed);
          const isWarningNode = isCurrent && isEscalated;

          let circleCls = "border-zinc-700 bg-zinc-900 text-zinc-500";
          let labelCls = "text-zinc-500";

          if (isCompleted) {
            circleCls = "border-emerald-500/60 bg-emerald-500/20 text-emerald-400";
            labelCls = "text-zinc-200";
          } else if (isErrorNode) {
            circleCls = "border-rose-500 bg-rose-500/20 text-rose-400";
            labelCls = "text-rose-300 font-medium";
          } else if (isWarningNode) {
            circleCls = "border-amber-500 bg-amber-500/20 text-amber-400 animate-pulse";
            labelCls = "text-amber-300 font-medium";
          } else if (isCurrent) {
            circleCls = "border-blue-500 bg-blue-500/20 text-blue-400 animate-pulse";
            labelCls = "text-zinc-100 font-medium";
          }

          return (
            <React.Fragment key={step.key}>
              <div className="flex items-center gap-2 shrink-0">
                <span
                  className={`w-6 h-6 rounded-full border flex items-center justify-center text-[11px] font-mono transition-colors ${circleCls}`}
                >
                  {isCompleted ? (
                    <Check className="w-3.5 h-3.5" />
                  ) : isErrorNode ? (
                    <X className="w-3.5 h-3.5" />
                  ) : isWarningNode ? (
                    <AlertTriangle className="w-3 h-3" />
                  ) : (
                    idx + 1
                  )}
                </span>
                <span className={`text-xs whitespace-nowrap ${labelCls}`}>{step.label}</span>
              </div>
              {idx < LIFECYCLE_STEPS.length - 1 && (
                <div
                  className={`h-px flex-1 min-w-[16px] transition-colors ${
                    idx < allCompletedBefore ? "bg-emerald-500/50" : "bg-zinc-800"
                  }`}
                />
              )}
            </React.Fragment>
          );
        })}
      </div>
    </div>
  );
}
