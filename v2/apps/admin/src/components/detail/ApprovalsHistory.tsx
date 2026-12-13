import React from "react";
import { gateLabel } from "@/lib/gates";
import { Approval } from "@/lib/api/schemas";
import { formatDateTime, formatTimeAgo } from "@/lib/api/formatters";
import { Badge, BadgeVariant } from "@/components/common/Badge";
import { ShieldCheckIcon } from "@/components/common/Icons";

interface ApprovalsHistoryProps {
  approvals: Approval[];
}

export function ApprovalsHistory({ approvals }: ApprovalsHistoryProps) {
  if (approvals.length === 0) {
    return (
      <div className="bg-surface border border-border rounded-card p-5 text-center text-xs text-muted">
        No human gate decisions recorded yet for this work item.
      </div>
    );
  }

  return (
    <div className="bg-surface border border-border rounded-card p-5 flex flex-col gap-4">
      <div>
        <h2 className="font-heading font-semibold text-base text-body">
          Gate Decisions ({approvals.length})
        </h2>
        <p className="text-xs text-muted">Historical human audit trail for spec and merge approvals</p>
      </div>

      <div className="flex flex-col gap-3">
        {approvals.map((app) => {
          let decisionVariant: BadgeVariant = "neutral";
          let decisionText = app.decision.replace("_", " ");

          if (app.decision === "approved") {
            decisionVariant = "success";
            decisionText = "Approved";
          } else if (app.decision === "changes_requested") {
            decisionVariant = "gate";
            decisionText = "Changes Requested";
          } else if (app.decision === "rejected") {
            decisionVariant = "danger";
            decisionText = "Rejected";
          }

          return (
            <div
              key={app.id}
              className="border border-border rounded-card p-3.5 bg-[#FAFAF8] flex flex-col gap-2"
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="font-semibold text-xs text-body">{gateLabel(app.gate)}</span>
                  <Badge variant={decisionVariant} className="text-[10px]">
                    {decisionText}
                  </Badge>
                </div>
                <span className="text-[11px] text-muted" title={app.decided_at}>
                  {formatTimeAgo(app.decided_at)}
                </span>
              </div>

              <div className="flex items-center gap-2 text-xs text-muted">
                <span>Decided by:</span>
                <span className="font-medium text-body">{app.decided_by.name}</span>
                <span className="text-[11px] capitalize">({app.decided_by.role})</span>
              </div>

              {app.comment && (
                <div className="mt-1 bg-surface border border-border/80 rounded p-2.5 text-xs text-[#2A2A30] italic font-sans">
                  &ldquo;{app.comment}&rdquo;
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

