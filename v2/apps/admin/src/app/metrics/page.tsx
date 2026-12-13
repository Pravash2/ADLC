"use client";

import React from "react";
import { Header } from "@/components/layout/Header";
import { useMetrics, useGoldenEvals } from "@/lib/api/hooks";
import { useProject } from "@/lib/project";
import { formatMoney, formatMinutes } from "@/lib/api/formatters";
import { Badge } from "@/components/common/Badge";

const NOT_MEASURED = "Not measured yet";

// Every number here is real or says it is unknown: no sample values in a real project.
function show<T>(value: T | null | undefined, format: (v: T) => string): string {
  return value === null || value === undefined ? NOT_MEASURED : format(value);
}

function percent(share: number): string {
  return `${Math.round(share * 100)}%`;
}

interface CardProps {
  label: string;
  value: string;
  note: string;
  loading: boolean;
}

function MetricCard({ label, value, note, loading }: CardProps) {
  const unknown = value === NOT_MEASURED;
  return (
    <div className="bg-surface border border-border rounded-card p-5 flex flex-col gap-1.5">
      <span className="text-xs text-muted font-medium">{label}</span>
      <span
        className={`font-heading font-semibold ${unknown ? "text-base text-muted" : "text-3xl text-body"}`}
      >
        {loading ? "…" : value}
      </span>
      <span className="text-xs text-muted">{note}</span>
    </div>
  );
}

export default function MetricsPage() {
  const { project } = useProject();
  const { data: metrics, isLoading } = useMetrics("all", project ?? undefined);
  const { data: golden, isLoading: isGoldenLoading } = useGoldenEvals();
  const hasCases = (golden?.total_cases ?? 0) > 0;

  return (
    <div className="flex flex-col gap-6 max-w-6xl w-full mx-auto pb-16">
      <Header
        title="Metrics"
        subtitle={project ? `How ADLC is doing on ${project}` : "How ADLC is doing, across every project"}
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        <MetricCard
          label="Median ticket → fix ready"
          value={show(metrics?.ticket_to_pr_median_min, formatMinutes)}
          note="From picking up the ticket to a tested fix"
          loading={isLoading}
        />
        <MetricCard
          label="Tickets done"
          value={show(metrics?.agent_done_share, percent)}
          note="Share of tickets that reached Done"
          loading={isLoading}
        />
        <MetricCard
          label="Cost per ticket"
          value={show(metrics?.cost_per_story_usd, formatMoney)}
          note="Model spend divided by tickets"
          loading={isLoading}
        />
        <MetricCard
          label="Human edit rate"
          value={show(metrics?.human_edit_rate, percent)}
          note="How much of the fix people changed before merging"
          loading={isLoading}
        />
        <MetricCard
          label="Bugs back after a fix"
          value={show(metrics?.escaped_bugs_per_story, (v) => v.toFixed(2))}
          note="Same bug reported again after the fix shipped"
          loading={isLoading}
        />
        <MetricCard
          label="Eval regressions"
          value={show(metrics?.golden_eval_regressions, String)}
          note="Past bugs the agent no longer solves"
          loading={isLoading}
        />
      </div>

      <section className="bg-surface border border-border rounded-card p-5 md:p-6 flex flex-col gap-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-4 border-b border-border">
          <div>
            <div className="flex items-center gap-2">
              <h2 className="font-heading font-semibold text-base text-body">Golden evals</h2>
              {!isGoldenLoading &&
                (hasCases ? (
                  <Badge variant={golden?.is_passing ? "success" : "danger"} className="text-xs">
                    {golden?.is_passing ? "Passing" : "Regressions"}
                  </Badge>
                ) : (
                  <Badge variant="neutral" className="text-xs">No cases yet</Badge>
                ))}
            </div>
            <p className="text-xs text-muted mt-0.5">
              Past bugs with a known root cause. Each model or prompt change must still find them.
            </p>
          </div>
        </div>

        {!isGoldenLoading && !hasCases && (
          <p className="text-sm text-muted">
            Nothing has been scored here yet. To score the root-cause step on past bugs, run{" "}
            <code className="font-mono text-xs bg-[#F7F7F4] px-1.5 py-0.5 rounded">uv run adlc eval</code>{" "}
            in a terminal. It uses model credit, so it never runs from a button.
          </p>
        )}

        {hasCases && (
          <div className="overflow-x-auto">
            <table className="w-full text-xs border-collapse">
              <thead>
                <tr className="text-left text-muted border-b border-border">
                  <th className="pb-3 font-medium">Case</th>
                  <th className="pb-3 font-medium">Topic</th>
                  <th className="pb-3 font-medium text-right">Score</th>
                  <th className="pb-3 font-medium text-right">Result</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#EEEEEA]">
                {golden?.results?.map((c) => (
                  <tr key={c.question_id}>
                    <td className="py-3 font-mono font-semibold text-body">{c.question_id}</td>
                    <td className="py-3 text-body">{c.topic}</td>
                    <td className="py-3 text-right font-mono">{percent(c.citation_score)}</td>
                    <td className="py-3 text-right">
                      <Badge variant={c.passed ? "success" : "danger"} className="text-[10px]">
                        {c.passed ? "Pass" : "Regression"}
                      </Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="bg-surface border border-border rounded-card p-5 md:p-6 flex flex-col gap-4">
        <div>
          <h2 className="font-heading font-semibold text-base text-body">Per ticket</h2>
          <p className="text-xs text-muted">Time to a fix, model cost and number of runs</p>
        </div>

        {!isLoading && (metrics?.per_story?.length ?? 0) === 0 ? (
          <p className="text-sm text-muted">No tickets yet. They appear here after the first run.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs border-collapse">
              <thead>
                <tr className="text-left text-muted border-b border-border">
                  <th className="pb-3 font-medium">Key</th>
                  <th className="pb-3 font-medium">Title</th>
                  <th className="pb-3 font-medium text-right">Time to fix</th>
                  <th className="pb-3 font-medium text-right">Cost</th>
                  <th className="pb-3 font-medium text-right">Runs</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#EEEEEA]">
                {metrics?.per_story?.map((story) => (
                  <tr key={story.external_key} className="hover:bg-[#FAFAF8]">
                    <td className="py-3 font-mono font-semibold text-body">{story.external_key}</td>
                    <td className="py-3 text-body max-w-xs truncate" title={story.title}>
                      {story.title}
                    </td>
                    <td className="py-3 text-right font-mono text-muted">
                      {story.minutes === null ? "—" : formatMinutes(story.minutes)}
                    </td>
                    <td className="py-3 text-right font-mono font-medium text-body">
                      {formatMoney(story.cost_usd)}
                    </td>
                    <td className="py-3 text-right text-muted">{story.runs}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
