"use client";

import { HelpTip } from "@/components/common/HelpTip";
import React, { useState } from "react";
import { gateLabel } from "@/lib/gates";
import { WorkItem, Run, Artifact, Gate, Decision } from "@/lib/api/schemas";
import { useCurrentUser, useCreateApproval } from "@/lib/api/hooks";
import { Button } from "@/components/common/Button";
import { Badge } from "@/components/common/Badge";
import {
  ShieldAlertIcon,
  CheckIcon,
  XIcon,
  AlertTriangleIcon,
} from "@/components/common/Icons";

interface ApprovalPanelProps {
  item: WorkItem;
  runs: Run[];
  artifacts: Artifact[];
}

export function ApprovalPanel({ item, runs, artifacts }: ApprovalPanelProps) {
  const { data: currentUser, setRole } = useCurrentUser();
  const createApprovalMutation = useCreateApproval();

  const [selectedDecision, setSelectedDecision] = useState<Decision | null>(null);
  const [comment, setComment] = useState("");
  const [validationError, setValidationError] = useState<string | null>(null);

  if (item.status !== "waiting_approval") {
    return null;
  }

  const gate: Gate = item.stage === "plan" ? "spec" : "merge";
  const gateTitle = gateLabel(gate);

  // Pick the latest run that triggered this gate
  const latestRun = runs.length > 0 ? runs[0] : null;

  // Pick matching artifact if applicable
  const matchingArtifact =
    gate === "spec"
      ? artifacts.find((a) => a.kind === "spec")
      : artifacts.find((a) => a.kind === "pr" || a.kind === "test_report");

  const isApproverOrAdmin =
    currentUser?.role === "admin" || currentUser?.role === "approver";

  const handleDecisionClick = (decision: Decision) => {
    setSelectedDecision(decision);
    setValidationError(null);
  };

  const handleSubmit = async () => {
    if (!selectedDecision) {
      setValidationError("Choose a decision first.");
      return;
    }

    if (
      (selectedDecision === "changes_requested" || selectedDecision === "rejected") &&
      (!comment || comment.trim() === "")
    ) {
      setValidationError("A feedback comment is required when requesting changes or rejecting.");
      return;
    }

    if (!latestRun) {
      setValidationError("No run found to attach this approval decision to.");
      return;
    }

    try {
      setValidationError(null);
      await createApprovalMutation.mutateAsync({
        run_id: latestRun.id,
        artifact_id: matchingArtifact?.id,
        gate,
        decision: selectedDecision,
        comment: comment.trim() ? comment.trim() : undefined,
      });
      // Reset local decision form
      setSelectedDecision(null);
      setComment("");
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to record gate decision.";
      setValidationError(msg);
    }
  };

  return (
    <div
      role="region"
      aria-label="Human gate approval"
      className="bg-[#FFFDF7] border-2 border-[#F1C7A8] rounded-card p-5 flex flex-col gap-4 shadow-sm"
    >
      {/* Header bar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-full bg-[#FFF1E6] text-[#9A3D0A] flex items-center justify-center shrink-0">
            <ShieldAlertIcon className="w-4 h-4" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h2 className="font-heading font-semibold text-base text-body">{gateTitle}</h2>
              <Badge variant="gate">Action Required</Badge>
            </div>
            <p className="text-xs text-muted mt-0.5">
              {gate === "spec"
                ? "The planning agent generated the specification. Review the plan below before authoring code."
                : "The agent opened PR & passed automated tests. Review the diff before merging to main."}
            </p>
          </div>
        </div>

        {/* Current user & role info */}
        <div className="flex items-center gap-2 bg-surface px-3 py-1.5 rounded-control border border-border text-xs">
          <span className="text-muted">Signed in as:</span>
          <span className="font-semibold text-body">{currentUser?.name || "Pravash"}</span>
          <Badge
            variant={isApproverOrAdmin ? "success" : "neutral"}
            className="capitalize text-[10px]"
          >
            {currentUser?.role || "approver"}
          </Badge>
        </div>
      </div>

      {/* Role permission warning if viewer */}
      {!isApproverOrAdmin && (
        <div className="bg-[#FFF1E6] border border-[#F1C7A8] text-[#9A3D0A] rounded-control p-3 text-xs flex flex-wrap items-center justify-between gap-2">
          <span>
            You are signed in as a <strong>Viewer</strong>. Only Users with <strong>Approver</strong> or{" "}
            <strong>Admin</strong> roles can submit gate decisions.
          </span>
          <Button
            size="sm"
            variant="secondary"
            onClick={() => setRole("approver")}
            className="text-xs h-8 min-h-0 bg-white"
          >
            Switch to Approver (Demo)
          </Button>
        </div>
      )}

      {/* Gate decision controls */}
      <div className="flex flex-col gap-3 pt-2 border-t border-[#F1C7A8]/50">
        <div className="flex flex-wrap items-center gap-2.5">
          <Button
            type="button"
            variant={selectedDecision === "approved" ? "success" : "secondary"}
            onClick={() => handleDecisionClick("approved")}
            disabled={!isApproverOrAdmin || createApprovalMutation.isPending}
            className={`min-w-[120px] ${
              selectedDecision === "approved" ? "ring-2 ring-[#16794A] ring-offset-1" : ""
            }`}
          >
            <CheckIcon className="w-4 h-4" />
            <span>{gate === "spec" ? "Approve analysis" : "I merged it"}</span>
          </Button>
          <HelpTip
            topic={gate === "spec" ? "approveAnalysis" : "approveMerge"}
            label={gate === "spec" ? "Approve analysis" : "I merged it"}
          />

          {gate === "spec" && (
          <Button
            type="button"
            variant={selectedDecision === "changes_requested" ? "warning" : "secondary"}
            onClick={() => handleDecisionClick("changes_requested")}
            disabled={!isApproverOrAdmin || createApprovalMutation.isPending}
            className={`min-w-[150px] ${
              selectedDecision === "changes_requested" ? "ring-2 ring-[#C2410C] ring-offset-1" : ""
            }`}
          >
            <AlertTriangleIcon className="w-4 h-4" />
            <span>Ask for a second look</span>
          </Button>
          )}
          {gate === "spec" && <HelpTip topic="reviseAnalysis" label="Ask for a second look" />}

          <Button
            type="button"
            variant={selectedDecision === "rejected" ? "danger" : "secondary"}
            onClick={() => handleDecisionClick("rejected")}
            disabled={!isApproverOrAdmin || createApprovalMutation.isPending}
            className={`min-w-[110px] ${
              selectedDecision === "rejected" ? "ring-2 ring-[#B42318] ring-offset-1" : ""
            }`}
          >
            <XIcon className="w-4 h-4" />
            <span>Reject</span>
          </Button>
          <HelpTip topic="reject" label="Reject" />
        </div>

        {/* Comment field (conditionally shown or always open if decision selected) */}
        {selectedDecision && (
          <div className="flex flex-col gap-2 mt-2 bg-surface p-4 rounded-card border border-border">
            <label htmlFor="gate-comment" className="text-xs font-semibold text-body flex items-center justify-between">
              <span>
                Feedback comment{" "}
                {selectedDecision === "approved" ? (
                  <span className="text-muted font-normal">(optional)</span>
                ) : (
                  <span className="text-danger font-medium">(required for agent guidance)</span>
                )}
              </span>
              <span className="text-[11px] text-muted">
                Decision: <strong className="capitalize">{selectedDecision.replace("_", " ")}</strong>
              </span>
            </label>
            <textarea
              id="gate-comment"
              rows={3}
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              placeholder={
                selectedDecision === "approved"
                  ? "Optional note or guidance for subsequent stage..."
                  : selectedDecision === "changes_requested"
                  ? "Specify what changes the agent needs to make to the plan or code..."
                  : "State reason for rejecting this work item..."
              }
              className="w-full text-xs p-3 rounded-control border border-border bg-[#FAFAF8] focus:bg-white focus:outline-none focus:ring-2 focus:ring-accent text-body resize-y"
            />

            {validationError && (
              <p className="text-xs text-danger font-medium">{validationError}</p>
            )}

            <div className="flex items-center justify-end gap-2 pt-2">
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => {
                  setSelectedDecision(null);
                  setComment("");
                  setValidationError(null);
                }}
                disabled={createApprovalMutation.isPending}
              >
                Cancel
              </Button>
              <Button
                type="button"
                variant={
                  selectedDecision === "approved"
                    ? "success"
                    : selectedDecision === "changes_requested"
                    ? "warning"
                    : "danger"
                }
                size="sm"
                onClick={handleSubmit}
                disabled={createApprovalMutation.isPending}
              >
                {createApprovalMutation.isPending ? "Submitting..." : "Confirm & Submit"}
              </Button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
