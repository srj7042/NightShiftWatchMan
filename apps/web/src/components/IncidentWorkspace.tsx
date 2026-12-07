"use client";

import React, { useState } from "react";
import {
  CheckCircle2,
  FileText,
  ShieldAlert,
  X,
  XCircle,
} from "lucide-react";
import type { IncidentDetail } from "@/lib/types";
import { api } from "@/lib/api";
import { AgentTimeline } from "./AgentTimeline";
import { DiffViewer } from "./DiffViewer";
import { EvidenceDrawer } from "./EvidenceDrawer";
import { IncidentStepper } from "./IncidentStepper";
import { RootCauseCard } from "./RootCauseCard";
import { VerificationHero } from "./VerificationHero";

const STATE_BADGE: Record<string, string> = {
  DETECTED: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  AWAITING_APPROVAL: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  ESCALATED_NEEDS_HUMAN: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  APPROVED: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  AUTO_APPROVED: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  REJECTED: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  FAILED: "bg-rose-500/15 text-rose-300 border-rose-500/30",
};

export function IncidentWorkspace({
  incident,
  onActionComplete,
}: {
  incident: IncidentDetail;
  onActionComplete: () => Promise<void>;
}) {
  const [modalMode, setModalMode] = useState<"approve" | "reject" | null>(null);
  const [reason, setReason] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reportMarkdown, setReportMarkdown] = useState<string | null>(null);
  const [selectedEvidenceRef, setSelectedEvidenceRef] = useState<string | null>(null);

  const canDecide =
    incident.state === "AWAITING_APPROVAL" || incident.state === "ESCALATED_NEEDS_HUMAN";

  const latestPatch = incident.patches[incident.patches.length - 1];
  const latestSandbox = incident.sandbox_runs[incident.sandbox_runs.length - 1];

  async function handleConfirmDecision(e: React.FormEvent) {
    e.preventDefault();
    if (!modalMode) return;
    if (reason.trim().length < 3) {
      setError("Please enter a brief justification (at least 3 characters).");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      if (modalMode === "approve") {
        await api.approveIncident(incident.id, reason.trim());
      } else {
        await api.rejectIncident(incident.id, reason.trim());
      }
      setReason("");
      setModalMode(null);
      await onActionComplete();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Action failed");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleViewReport() {
    if (reportMarkdown) {
      setReportMarkdown(null);
      return;
    }
    setError(null);
    try {
      const rep = await api.incidentReport(incident.id);
      setReportMarkdown(rep.markdown);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load report");
    }
  }

  return (
    <div className="space-y-6">
      {/* Sticky Action Bar */}
      <div className="sticky top-0 z-20 rounded-xl border border-zinc-800 bg-[#0d1016]/95 backdrop-blur px-4 py-3 flex flex-wrap items-center justify-between gap-3 shadow-lg">
        <div className="min-w-0">
          <div className="flex items-center gap-2 text-xs font-mono text-zinc-400">
            <span>{incident.id}</span>
            <span>•</span>
            <span>{incident.service}</span>
            <span>•</span>
            <span className="uppercase">{incident.severity}</span>
            <span
              className={`ml-1 px-2 py-0.5 rounded-md text-[11px] border ${
                STATE_BADGE[incident.state] || "bg-zinc-800 text-zinc-300 border-zinc-700"
              }`}
            >
              {incident.state}
            </span>
          </div>
          <h2 className="mt-1 text-base font-semibold text-zinc-100 truncate">{incident.title}</h2>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {canDecide && (
            <>
              <button
                type="button"
                onClick={() => {
                  setError(null);
                  setModalMode("approve");
                }}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 text-white transition"
              >
                <CheckCircle2 className="w-3.5 h-3.5" />
                Approve
              </button>
              <button
                type="button"
                onClick={() => {
                  setError(null);
                  setModalMode("reject");
                }}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-medium border border-zinc-700 bg-transparent hover:bg-zinc-800 text-zinc-200 transition"
              >
                <XCircle className="w-3.5 h-3.5" />
                Reject
              </button>
            </>
          )}
          <button
            type="button"
            onClick={handleViewReport}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border border-zinc-700 bg-zinc-900 hover:bg-zinc-800 text-zinc-200 transition"
          >
            <FileText className="w-3.5 h-3.5" />
            Incident Report
          </button>
        </div>
      </div>

      {/* Lifecycle Stepper */}
      <IncidentStepper state={incident.state} />

      {incident.escalated_reason && (
        <div className="rounded-xl border border-amber-500/40 bg-amber-950/25 p-4 flex items-start gap-3 text-sm text-amber-200">
          <ShieldAlert className="w-4 h-4 mt-0.5 shrink-0 text-amber-400" />
          <div>
            <div className="font-semibold">Escalated to Human Operator</div>
            <div className="text-xs text-amber-200/90 mt-0.5">{incident.escalated_reason}</div>
          </div>
        </div>
      )}

      {incident.approvals.length > 0 && (
        <div className="rounded-xl border border-zinc-800 bg-zinc-900/40 px-4 py-3 text-xs font-mono text-zinc-300 space-y-1">
          {incident.approvals.map((a) => (
            <div key={a.id}>
              [{a.decision.toUpperCase()}] by {a.actor}: &ldquo;{a.reason}&rdquo; ({a.created_at})
            </div>
          ))}
        </div>
      )}

      {/* Report Modal */}
      {reportMarkdown && (
        <div className="rounded-xl border border-blue-500/40 bg-[#0d1016] p-4">
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs font-mono text-blue-400 uppercase">
              Auditable Incident Report
            </span>
            <button
              type="button"
              onClick={() => setReportMarkdown(null)}
              className="text-xs text-zinc-400 hover:text-zinc-200"
            >
              Close
            </button>
          </div>
          <pre className="text-xs font-mono text-zinc-200 whitespace-pre-wrap overflow-x-auto max-h-80">
            {reportMarkdown}
          </pre>
        </div>
      )}

      {/* Hero Verification Panel */}
      {latestSandbox && <VerificationHero sandboxRun={latestSandbox} />}

      {/* Root-Cause Card + Evidence Chips */}
      <RootCauseCard
        hypotheses={incident.hypotheses}
        onSelectEvidence={(ref) => setSelectedEvidenceRef(ref)}
      />

      {/* Real Diff Viewer */}
      {latestPatch && (
        <div className="rounded-xl border border-zinc-800 bg-zinc-900/40 p-5 space-y-3">
          <h3 className="text-xs font-mono uppercase tracking-wider text-zinc-400">
            Proposed Patch
          </h3>
          <DiffViewer
            diff={latestPatch.unified_diff}
            targetFile={latestPatch.target_file}
            summary={latestPatch.explanation}
            policyValidated={latestPatch.policy_validated}
          />
        </div>
      )}

      {/* Agent Activity Timeline */}
      <AgentTimeline runs={incident.agent_runs} />

      {/* Evidence Side Drawer */}
      <EvidenceDrawer
        selectedRef={selectedEvidenceRef}
        incident={incident}
        onClose={() => setSelectedEvidenceRef(null)}
      />

      {/* Confirmation Modal */}
      {modalMode && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-xs">
          <form
            onSubmit={handleConfirmDecision}
            className="w-full max-w-md rounded-xl border border-zinc-800 bg-[#0d1016] p-5 space-y-4 shadow-2xl"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold text-zinc-100">
                {modalMode === "approve" ? "Confirm Remediation Approval" : "Confirm Rejection"}
              </h3>
              <button
                type="button"
                onClick={() => setModalMode(null)}
                className="p-1 rounded-lg text-zinc-400 hover:text-zinc-200"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="rounded-lg border border-zinc-800 bg-zinc-950/70 p-3 text-xs space-y-1.5">
              <div className="text-zinc-400">
                Incident: <span className="font-mono text-zinc-200">{incident.id}</span>
              </div>
              {latestPatch ? (
                <div className="text-zinc-400">
                  Patch: <span className="font-mono text-zinc-200">{latestPatch.target_file}</span>{" "}
                  — {latestPatch.explanation}
                </div>
              ) : (
                <div className="text-zinc-400">No code patch proposed (escalated incident).</div>
              )}
              {latestSandbox && (
                <div className="text-zinc-400">
                  Sandbox:{" "}
                  <span className="font-mono text-emerald-400">
                    {latestSandbox.tests_passed} passed / {latestSandbox.tests_failed} failed
                  </span>{" "}
                  ({latestSandbox.duration_ms} ms,{" "}
                  {latestSandbox.recovery_verified ? "recovery verified" : "not verified"})
                </div>
              )}
            </div>

            <div className="space-y-1.5">
              <label className="block text-xs font-medium text-zinc-300">
                Audit Rationale (required)
              </label>
              <input
                type="text"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder="Enter justification recorded in the audit trail..."
                className="w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-500 focus:outline-none focus:border-blue-500"
                required
              />
            </div>

            {error && <p className="text-xs text-rose-400">{error}</p>}

            <div className="flex items-center justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={() => setModalMode(null)}
                className="px-3.5 py-1.5 rounded-lg text-xs font-medium border border-zinc-700 text-zinc-300 hover:bg-zinc-800"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={submitting}
                className={`px-4 py-1.5 rounded-lg text-xs font-semibold text-white disabled:opacity-50 transition ${
                  modalMode === "approve"
                    ? "bg-emerald-600 hover:bg-emerald-500"
                    : "bg-rose-600 hover:bg-rose-500"
                }`}
              >
                {submitting
                  ? "Submitting..."
                  : modalMode === "approve"
                    ? "Confirm Approval"
                    : "Confirm Rejection"}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
