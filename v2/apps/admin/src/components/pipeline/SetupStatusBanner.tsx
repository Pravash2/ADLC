"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useSetupStatus } from "@/lib/api/hooks";
import { SettingsIcon, CheckIcon } from "@/components/common/Icons";

export function SetupStatusBanner() {
  const { data: status, isLoading } = useSetupStatus();
  const [dismissed, setDismissed] = useState(false);

  if (isLoading || !status || dismissed) {
    return null;
  }

  const isComplete = status.is_complete;

  if (!isComplete) {
    return (
      <div
        role="region"
        aria-label="Setup Incomplete Alert"
        className="bg-amber-50 border border-amber-200 rounded-card p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs"
      >
        <div className="flex items-start gap-3">
          <span className="w-6 h-6 rounded-full bg-amber-100 text-amber-700 flex items-center justify-center font-bold shrink-0 mt-0.5">
            !
          </span>
          <div>
            <span className="font-semibold text-amber-900 block text-sm">Pipeline setup incomplete</span>
            <span className="text-amber-800">
              {status.missing && status.missing.length > 0
                ? `Still needed: ${status.missing.join(", ")}. Add it to v2/.env and restart the API.`
                : "Connect Jira and a model API key to activate runs."}
            </span>
          </div>
        </div>

        <Link
          href="/settings"
          className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-control bg-amber-600 hover:bg-amber-700 text-white font-semibold text-xs transition-colors shrink-0 shadow-xs"
        >
          <SettingsIcon className="w-3.5 h-3.5" />
          <span>Open Settings →</span>
        </Link>
      </div>
    );
  }

  // When setup is complete, show an integrations summary bar with quick access to the wizard
  return (
    <div
      role="region"
      aria-label="Pipeline Integrations Status"
      className="bg-surface border border-border rounded-card px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-xs"
    >
      <div className="flex flex-wrap items-center gap-2.5">
        <span className="font-semibold text-body flex items-center gap-1.5">
          <span className="w-2 h-2 rounded-full bg-success" />
          Integrations:
        </span>
        {[
          { label: "Jira", on: status.jira_connected },
          { label: status.github_connected ? "GitHub PRs" : "Local patches", on: true },
          { label: "Model API key", on: status.llm_configured },
          { label: "Langfuse", on: status.langfuse_connected },
        ].map((chip) => (
          <span
            key={chip.label}
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium border border-border ${
              chip.on ? "bg-[#FAFAF8] text-body" : "bg-transparent text-muted"
            }`}
          >
            {chip.on ? <CheckIcon className="w-3 h-3 text-success" /> : <span aria-hidden>–</span>}
            {chip.label}
            {!chip.on && <span className="sr-only"> (not set up)</span>}
          </span>
        ))}
      </div>

      <div className="flex items-center gap-3">
        <Link
          href="/settings"
          className="inline-flex items-center gap-1 text-xs font-semibold text-accent hover:underline"
        >
          <span>Manage in Settings</span>
          <SettingsIcon className="w-3 h-3" />
        </Link>
      </div>
    </div>
  );
}
