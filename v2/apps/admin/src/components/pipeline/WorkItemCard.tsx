import React from "react";
import Link from "next/link";
import { WorkItem } from "@/lib/api/schemas";
import { formatMoney } from "@/lib/api/formatters";
import { Badge } from "@/components/common/Badge";

interface WorkItemCardProps {
  item: WorkItem;
}

export function WorkItemCard({ item }: WorkItemCardProps) {
  const isWaitingApproval = item.status === "waiting_approval";
  const isRunning = item.status === "running";
  const isDone = item.status === "done";
  const isBlocked = item.status === "blocked";

  let statusBadgeVariant: "gate" | "accent" | "success" | "danger" | "neutral" = "neutral";
  let statusText = item.status.replace("_", " ");

  if (isWaitingApproval) {
    statusBadgeVariant = "gate";
    statusText = "Needs review";
  } else if (isRunning) {
    statusBadgeVariant = "accent";
    statusText = "Running";
  } else if (isDone) {
    statusBadgeVariant = "success";
    statusText = "Completed";
  } else if (isBlocked) {
    statusBadgeVariant = "danger";
    statusText = "Blocked";
  }

  return (
    <Link
      href={`/work-items/${item.id}`}
      className="group block bg-surface border border-border hover:border-accent hover:shadow-sm rounded-card p-3.5 transition-all focus-visible:outline-2 focus-visible:outline-accent"
    >
      {/* Top row: Key + Epic chip + Status chip */}
      <div className="flex flex-wrap items-center justify-between gap-1.5 mb-2">
        <div className="flex items-center gap-1.5 min-w-0">
          <span className="font-heading font-semibold text-xs text-body group-hover:text-accent transition-colors whitespace-nowrap">
            {item.external_key}
          </span>
          {item.epic && (
            <span className="text-[11px] text-muted truncate max-w-[110px]" title={item.epic}>
              · {item.epic}
            </span>
          )}
        </div>
        <Badge variant={statusBadgeVariant} className="text-[10px] px-1.5 py-0.5">
          {isRunning && (
            <span className="w-1.5 h-1.5 rounded-full bg-accent animate-pulse mr-0.5" />
          )}
          {statusText}
        </Badge>
      </div>

      {/* Title */}
      <h3 className="font-medium text-xs text-body leading-snug line-clamp-2 mb-2.5 group-hover:text-body/90">
        {item.title}
      </h3>

      {/* Bottom metadata: Cost + Points / Branch info */}
      <div className="flex items-center justify-between text-[11px] text-muted pt-2 border-t border-border/50">
        <span className="font-medium text-body font-mono">
          {formatMoney(item.total_cost_usd)}
        </span>
        <div className="flex items-center gap-1.5">
          {item.story_points && (
            <span className="bg-[#EFEFEC] text-[#4B4B53] px-1.5 py-0.2 rounded text-[10px] font-medium">
              {item.story_points} pt
            </span>
          )}
          {item.pr_url && (
            <span className="text-accent-text font-medium text-[10px]">PR ready</span>
          )}
        </div>
      </div>
    </Link>
  );
}
