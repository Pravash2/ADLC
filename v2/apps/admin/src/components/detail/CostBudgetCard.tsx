import React from "react";
import { formatMoney } from "@/lib/api/formatters";

interface CostBudgetCardProps {
  totalCostUsd: string;
  costLimitUsd: string;
  className?: string;
}

export function CostBudgetCard({ totalCostUsd, costLimitUsd, className = "" }: CostBudgetCardProps) {
  const cost = parseFloat(totalCostUsd) || 0;
  const limit = parseFloat(costLimitUsd) || 1;
  const percent = Math.min(100, Math.round((cost / limit) * 100));

  let barColor = "bg-[#16794A]"; // green
  let statusText = "Within budget";
  let statusColor = "text-[#14663E]";

  if (percent >= 100) {
    barColor = "bg-[#B42318]"; // red
    statusText = "Budget limit reached";
    statusColor = "text-[#A11D12]";
  } else if (percent >= 75) {
    barColor = "bg-[#C2410C]"; // amber
    statusText = "Near budget limit";
    statusColor = "text-[#9A3D0A]";
  }

  return (
    <div className={`bg-surface border border-border rounded-card p-4 flex flex-col gap-3 ${className}`}>
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-muted uppercase tracking-wider">Cost / Budget</span>
        <span className={`text-xs font-semibold ${statusColor}`}>{statusText}</span>
      </div>

      <div className="flex items-baseline justify-between">
        <span className="font-heading font-semibold text-xl text-body">
          {formatMoney(totalCostUsd)}
        </span>
        <span className="text-xs text-muted">
          Limit: <span className="font-medium text-body">{formatMoney(costLimitUsd)}</span>
        </span>
      </div>

      <div className="w-full bg-[#EFEFEC] h-2 rounded-full overflow-hidden">
        <div
          className={`h-full ${barColor} transition-all duration-300 rounded-full`}
          style={{ width: `${percent}%` }}
          role="progressbar"
          aria-valuenow={percent}
          aria-valuemin={0}
          aria-valuemax={100}
        />
      </div>

      <div className="flex justify-between text-[11px] text-muted">
        <span>{percent}% spent</span>
        <span>{formatMoney((limit - cost > 0 ? (limit - cost).toFixed(2) : "0.00"))} remaining</span>
      </div>
    </div>
  );
}

