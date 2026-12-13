import React from "react";
import { Run } from "@/lib/api/schemas";
import {
  formatMoney,
  formatDateTime,
  formatTokens,
  formatDuration,
  formatSeconds,
} from "@/lib/api/formatters";
import { Badge, BadgeVariant } from "@/components/common/Badge";
import { ClockIcon, ExternalLinkIcon } from "@/components/common/Icons";

interface RunsListProps {
  runs: Run[];
}

export function RunsList({ runs }: RunsListProps) {
  if (runs.length === 0) {
    return (
      <div className="bg-surface border border-border rounded-card p-6 text-center text-xs text-muted">
        No agent runs recorded yet.
      </div>
    );
  }

  return (
    <div className="bg-surface border border-border rounded-card p-5 flex flex-col gap-4">
      <div>
        <h2 className="font-heading font-semibold text-base text-body">Agent Runs ({runs.length})</h2>
        <p className="text-xs text-muted">Orchestrator execution logs and token accounting</p>
      </div>

      <div className="flex flex-col gap-3">
        {runs.map((run) => {
          let statusVariant: BadgeVariant = "neutral";
          if (run.status === "succeeded") statusVariant = "success";
          else if (run.status === "running") statusVariant = "accent";
          else if (run.status === "failed") statusVariant = "danger";

          // the agent's own working time; wall-clock time would count hours waiting at a gate
          const duration =
            run.agent_seconds != null
              ? formatSeconds(run.agent_seconds)
              : formatDuration(run.started_at, run.ended_at);

          return (
            <div
              key={run.id}
              className="border border-border rounded-card p-3.5 bg-[#FAFAF8] flex flex-col gap-2.5"
            >
              {/* Header row: Stage + Attempt + Status */}
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Badge variant="outline" className="capitalize text-[11px] font-semibold">
                    {run.stage}
                  </Badge>
                  <span className="text-xs text-muted font-medium">Attempt #{run.attempt}</span>
                </div>
                <Badge variant={statusVariant} className="text-[10px] capitalize">
                  {run.status === "running" && (
                    <span className="w-1.5 h-1.5 rounded-full bg-accent animate-pulse mr-0.5" />
                  )}
                  {run.status}
                </Badge>
              </div>

              {/* Model and execution info */}
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
                <span className="font-mono text-[11px] text-body">{run.model}</span>
                <div className="flex items-center gap-1 text-[11px]">
                  <ClockIcon className="w-3.5 h-3.5 text-muted" />
                  <span>{duration}</span>
                </div>
              </div>

              {/* Tokens and Cost */}
              <div className="flex items-center justify-between text-xs pt-2 border-t border-border/60">
                <span className="text-[11px] text-muted">
                  {formatTokens(run.input_tokens)} in · {formatTokens(run.output_tokens)} out
                  <span className="text-muted/70"> ({run.steps_used} steps)</span>
                </span>
                <span className="font-mono font-semibold text-body">
                  {formatMoney(run.cost_usd)}
                </span>
              </div>

              {/* Langfuse trace link */}
              {run.langfuse_trace_id && (
                <div className="pt-1 flex items-center justify-between text-[11px] text-muted">
                  <span>Langfuse Trace:</span>
                  <span className="font-mono text-accent-text truncate max-w-[180px]">
                    {run.langfuse_trace_id}
                  </span>
                </div>
              )}

              {/* Error callout if failed */}
              {run.error && (
                <div className="bg-danger-soft border border-danger/20 text-danger-text rounded p-2 text-xs">
                  <strong>Error:</strong> {run.error}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

