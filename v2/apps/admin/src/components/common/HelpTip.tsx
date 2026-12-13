"use client";

import React, { useId, useState } from "react";
import { HELP, HelpKey } from "@/lib/help";

interface HelpTipProps {
  topic: HelpKey;
  label: string; // the button it explains, for screen readers: "What does Sync Jira do?"
}

// A small "?" that opens a short note: what the button does and what it costs.
export function HelpTip({ topic, label }: HelpTipProps) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const help = HELP[topic];

  return (
    <span className="relative inline-flex">
      <button
        type="button"
        aria-label={`What does ${label} do?`}
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((v) => !v)}
        onBlur={() => setOpen(false)}
        onKeyDown={(e) => e.key === "Escape" && setOpen(false)}
        className="w-5 h-5 rounded-full border border-border text-[11px] font-semibold text-muted hover:text-body hover:border-border-strong flex items-center justify-center"
      >
        ?
      </button>
      {open && (
        <span
          id={id}
          role="note"
          className="absolute right-0 top-7 z-30 w-64 bg-surface border border-border rounded-control shadow-md p-3 text-xs text-body flex flex-col gap-1.5 text-left font-normal"
        >
          <span>{help.what}</span>
          <span className="text-muted">
            <strong className="font-medium text-body">Cost: </strong>
            {help.cost}
          </span>
        </span>
      )}
    </span>
  );
}
