"use client";

import React from "react";
import Link from "next/link";
import { Header } from "@/components/layout/Header";
import { Badge } from "@/components/common/Badge";
import { useLearning } from "@/lib/api/hooks";
import { useProject } from "@/lib/project";

const GATE_NAMES: Record<string, string> = { rca: "Gate 1: the analysis", merge: "Gate 2: the fix" };
const DECISIONS: Record<string, string> = {
  rejected: "Rejected",
  changes_requested: "Second look",
  approved: "Approved",
};

// What the gates teach: how often people say yes, why they say no, and what to change.
export default function LearningPage() {
  const { project } = useProject();
  const { data, isLoading, error } = useLearning(project ?? undefined);

  return (
    <div className="flex flex-col gap-6 max-w-5xl w-full mx-auto pb-16">
      <Header
        title="Learning"
        subtitle={`What people said at the gates${project ? ` for ${project}` : ""}, and what to change because of it.`}
      />
      {isLoading && <p className="text-sm text-muted">Loading…</p>}
      {error && <p className="text-sm text-danger">Could not load: {(error as Error).message}</p>}

      {data && data.decisions === 0 && (
        <p className="text-sm text-muted bg-surface border border-border rounded-card p-5">
          Nothing decided yet. Every Approve, Reject or Second look at a gate lands here, with the reason given.
        </p>
      )}

      {data && data.decisions > 0 && (
        <>
          <section className="grid grid-cols-1 sm:grid-cols-3 gap-4" aria-label="Gate numbers">
            <div className="bg-surface border border-border rounded-card p-5">
              <div className="font-heading font-semibold text-2xl">
                {data.first_try_rate === null ? "—" : `${Math.round(data.first_try_rate * 100)}%`}
              </div>
              <div className="text-xs text-muted">analyses approved on the first try</div>
            </div>
            {data.gates.map((g) => (
              <div key={g.gate} className="bg-surface border border-border rounded-card p-5 text-xs flex flex-col gap-1">
                <div className="font-medium text-body text-sm">{GATE_NAMES[g.gate] ?? g.gate}</div>
                <span>Approved: {g.approved}</span>
                <span>Second look: {g.changes_requested}</span>
                <span>Rejected: {g.rejected}</span>
              </div>
            ))}
          </section>

          <section className="bg-surface border border-border rounded-card p-5 flex flex-col gap-4" aria-label="Suggestions">
            <div>
              <h2 className="font-heading font-semibold text-base">Suggestions</h2>
              <p className="text-xs text-muted">
                From the words in the reasons people gave. No model is called. Change what fits in{" "}
                <Link href="/settings" className="underline">Settings</Link> or adlc.yaml.
              </p>
            </div>
            {data.themes.length === 0 && <p className="text-sm text-muted">No pattern in the reasons yet.</p>}
            {data.themes.map((t) => (
              <div key={t.code} className="border-t border-border pt-3 flex flex-col gap-1">
                <div className="flex items-center gap-2">
                  <span className="font-medium text-sm text-body">{t.label}</span>
                  <Badge variant="neutral" className="text-[10px]">{t.count}×</Badge>
                  <span className="text-[11px] text-muted">{t.tickets.join(", ")}</span>
                </div>
                <p className="text-sm text-body">{t.suggestion}</p>
              </div>
            ))}
            {data.unmatched > 0 && (
              <p className="text-xs text-muted">{data.unmatched} reason(s) fit no pattern: read them below.</p>
            )}
          </section>

          <section className="bg-surface border border-border rounded-card p-5 flex flex-col gap-2" aria-label="Reasons">
            <h2 className="font-heading font-semibold text-base">Reasons given</h2>
            {data.reasons.length === 0 && <p className="text-sm text-muted">Every decision so far was an approval.</p>}
            <ul className="divide-y divide-[#EEEEEA] text-sm">
              {data.reasons.map((r) => (
                <li key={`${r.ticket}-${r.at}`} className="py-2 flex flex-col gap-0.5">
                  <span className="text-xs text-muted">
                    {r.ticket} · {GATE_NAMES[r.gate] ?? r.gate} · {DECISIONS[r.decision] ?? r.decision} · {r.by} ·{" "}
                    {new Date(r.at).toLocaleDateString()}
                  </span>
                  <span className="text-body">{r.comment}</span>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </div>
  );
}
