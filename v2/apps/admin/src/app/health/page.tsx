"use client";

import React from "react";
import { Header } from "@/components/layout/Header";
import { useHealth, useSetupStatus } from "@/lib/api/hooks";
import { CheckCircleIcon, AlertCircleIcon } from "@/components/common/Icons";

function Row({ name, ok, detail }: { name: string; ok: boolean; detail: string }) {
  return (
    <li className="flex items-start gap-3 py-3">
      {ok ? (
        <CheckCircleIcon className="w-4 h-4 text-success mt-0.5 shrink-0" />
      ) : (
        <AlertCircleIcon className="w-4 h-4 text-danger mt-0.5 shrink-0" />
      )}
      <div className="flex flex-col min-w-0">
        <span className="text-sm font-medium text-body">{name}</span>
        <span className={`text-xs ${ok ? "text-muted" : "text-danger"}`}>{detail}</span>
      </div>
    </li>
  );
}

export default function HealthPage() {
  const { data: health, isLoading, isError } = useHealth();
  const { data: setup } = useSetupStatus();

  // "Set up" means the keys are there, not that the service answered just now.
  const integrations = setup
    ? [
        { name: "Jira", ok: setup.jira_connected, detail: setup.jira_connected ? "Set up" : "Not set up: add the Jira keys to v2/.env" },
        { name: "Model API key", ok: setup.llm_configured, detail: setup.llm_configured ? "Set up" : "Not set up: runs use the mock model" },
        { name: "Langfuse", ok: setup.langfuse_connected, detail: setup.langfuse_connected ? "Set up: every ticket has a trace" : "Optional: not set up, so there are no traces" },
      ]
    : [];

  return (
    <div className="flex flex-col gap-6 max-w-3xl w-full mx-auto pb-16">
      <Header title="Health" subtitle="Is ADLC able to work right now? Checked every 30 seconds." />

      <section className="bg-surface border border-border rounded-card p-5" aria-label="Health checks">
        <div className="flex items-center justify-between pb-3 border-b border-border">
          <h2 className="font-heading font-semibold text-base text-body">
            {isLoading ? "Checking…" : isError ? "Could not reach the API" : health?.ok ? "All good" : "Needs attention"}
          </h2>
          {health && (
            <span className="text-xs text-muted">
              Last checked {new Date(health.checked_at).toLocaleTimeString()}
            </span>
          )}
        </div>
        {isError && (
          <p className="text-sm text-danger pt-3">
            The dashboard API does not answer. Start it with <code className="font-mono">uv run adlc api</code>.
          </p>
        )}
        <ul className="divide-y divide-[#EEEEEA]">
          {health?.checks.map((check) => <Row key={check.name} {...check} />)}
        </ul>
      </section>

      {integrations.length > 0 && (
        <section className="bg-surface border border-border rounded-card p-5" aria-label="Integrations">
          <h2 className="font-heading font-semibold text-base text-body pb-3 border-b border-border">
            Integrations
          </h2>
          <ul className="divide-y divide-[#EEEEEA]">
            {integrations.map((row) => <Row key={row.name} {...row} />)}
          </ul>
        </section>
      )}
    </div>
  );
}
