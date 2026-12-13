import React from "react";
import Link from "next/link";
import { formatMinutes, formatMoney } from "@/lib/api/formatters";
import { WorkItem, MetricsResponse } from "@/lib/api/schemas";

interface StatTilesProps {
  items: WorkItem[];
  metrics?: MetricsResponse;
}

export function StatTiles({ items, metrics }: StatTilesProps) {
  // 1. Waiting for you: count items in waiting_approval
  const waitingForYou = items.filter((item) => item.status === "waiting_approval").length;

  // 2. Agents running: count items with status === "running"
  const agentsRunning = items.filter((item) => item.status === "running").length;

  // 3. Spent vs cap: compute sum of total_cost_usd and cost_limit_usd string values
  // Parse decimal parts purely without float floating precision issues for whole cents
  let spentCents = 0;
  let capCents = 0;
  items.forEach((item) => {
    const sParts = (item.total_cost_usd || "0").split(".");
    const cParts = (item.cost_limit_usd || "0").split(".");
    const sWhole = parseInt(sParts[0] || "0", 10);
    const sFrac = parseInt((sParts[1] || "00").padEnd(2, "0").slice(0, 2), 10);
    const cWhole = parseInt(cParts[0] || "0", 10);
    const cFrac = parseInt((cParts[1] || "00").padEnd(2, "0").slice(0, 2), 10);
    spentCents += sWhole * 100 + sFrac;
    capCents += cWhole * 100 + cFrac;
  });

  const spentStr = (spentCents / 100).toFixed(2);
  const capStr = (capCents / 100).toFixed(2);

  // 4. Median ticket-to-fix: real or "not measured yet", never a sample number
  const medianMinutes = metrics?.ticket_to_pr_median_min ?? null;
  const overCap = capCents > 0 && spentCents > capCents;
  const regressions = metrics?.golden_eval_regressions ?? null;

  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3.5">
      {/* Tile 1: Waiting for human */}
      <div className="bg-surface border border-border rounded-card p-4 flex flex-col justify-between">
        <span className="text-xs text-muted font-medium">Waiting for you</span>
        <div className="flex items-baseline gap-2 mt-1">
          <span className="text-2xl font-heading font-semibold text-gate">
            {waitingForYou}
          </span>
          <span className="text-xs text-muted">gates pending</span>
        </div>
        <span className="text-[11px] text-gate-text mt-1">Review analysis · Review fix</span>
      </div>

      {/* Tile 2: Agents running */}
      <div className="bg-surface border border-border rounded-card p-4 flex flex-col justify-between">
        <span className="text-xs text-muted font-medium">Agents running</span>
        <div className="flex items-baseline gap-2 mt-1">
          <span className="text-2xl font-heading font-semibold text-accent-text">
            {agentsRunning}
          </span>
          <span className="text-xs text-muted">active runs</span>
        </div>
        <span className="text-[11px] text-muted mt-1">Diagnostic, code & test loops</span>
      </div>

      {/* Tile 3: Spent vs cap */}
      <div className="bg-surface border border-border rounded-card p-4 flex flex-col justify-between">
        <span className="text-xs text-muted font-medium">Spent vs cap</span>
        <div className="flex items-baseline gap-1.5 mt-1">
          <span className="text-2xl font-heading font-semibold text-body">
            {formatMoney(spentStr)}
          </span>
          <span className="text-xs text-muted">/ {formatMoney(capStr)}</span>
        </div>
        <span className={`text-[11px] mt-1 ${overCap ? "text-danger" : "text-success-text"}`}>
          {capCents === 0 ? "No tickets yet" : overCap ? "Over the budget cap" : "Under the budget cap"}
        </span>
      </div>

      {/* Tile 4: Median ticket-to-PR */}
      <div className="bg-surface border border-border rounded-card p-4 flex flex-col justify-between">
        <span className="text-xs text-muted font-medium">Median ticket → fix ready</span>
        <div className="flex items-baseline gap-2 mt-1">
          {medianMinutes === null ? (
            <span className="text-sm text-muted">Not measured yet</span>
          ) : (
            <>
              <span className="text-2xl font-heading font-semibold text-body">
                {formatMinutes(medianMinutes)}
              </span>
              <span className="text-xs text-muted font-medium">target under 60 min</span>
            </>
          )}
        </div>
        <span className="text-[11px] text-muted mt-1">Evidence, root cause, fix and tests</span>
      </div>

      {/* Tile 5: Golden Evals */}
      <Link
        href="/metrics"
        className="bg-surface border border-border hover:border-border-strong rounded-card p-4 flex flex-col justify-between transition-colors group"
      >
        <span className="text-xs text-muted font-medium group-hover:text-body transition-colors">
          Golden evals
        </span>
        <div className="flex items-baseline gap-2 mt-1">
          {regressions === null ? (
            <span className="text-sm text-muted">No cases yet</span>
          ) : (
            <>
              <span className={`text-2xl font-heading font-semibold ${regressions > 0 ? "text-danger" : "text-success"}`}>
                {regressions}
              </span>
              <span className="text-xs text-muted">regressions</span>
            </>
          )}
        </div>
        <span className="text-[11px] text-muted mt-1 font-medium">See Metrics →</span>
      </Link>
    </div>
  );
}
