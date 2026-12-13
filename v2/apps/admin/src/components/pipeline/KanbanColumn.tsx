import React from "react";
import { WorkItem } from "@/lib/api/schemas";
import { WorkItemCard } from "./WorkItemCard";

interface KanbanColumnProps {
  id: string;
  title: string;
  items: WorkItem[];
  isGate?: boolean;
  emptyHint?: string; // what to do when this column is empty
}

export function KanbanColumn({ title, items, isGate = false, emptyHint = "Nothing here right now" }: KanbanColumnProps) {
  return (
    <div role="group" aria-label={title} className="flex flex-col min-w-0 bg-[#F1F1ED]/80 rounded-card border border-border/70 p-2.5">
      {/* Column Header */}
      <div className="flex items-center justify-between gap-2 px-1.5 py-1 mb-2">
        <div className="flex items-center gap-2 min-w-0">
          <span className="font-heading font-semibold text-xs text-body leading-tight">
            {title}
          </span>
          {isGate && (
            <span className="text-[10px] font-semibold text-gate-text bg-gate-soft px-1.5 py-0.5 rounded border border-[#FBD1B7]">
              Gate
            </span>
          )}
        </div>
        <span className="w-5 h-5 rounded-full bg-surface text-muted border border-border text-[11px] font-medium flex items-center justify-center shrink-0">
          {items.length}
        </span>
      </div>

      {/* Cards container */}
      <div className="flex flex-col gap-2 overflow-y-auto flex-1 min-h-[72px]">
        {items.length === 0 ? (
          <div className="flex-1 flex items-center justify-center border border-dashed border-border rounded-control p-4 text-center text-xs text-muted/70">
            {emptyHint}
          </div>
        ) : (
          items.map((item) => <WorkItemCard key={item.id} item={item} />)
        )}
      </div>
    </div>
  );
}
