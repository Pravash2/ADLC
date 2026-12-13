"use client";

import React, { useState, useMemo } from "react";
import { Header } from "@/components/layout/Header";
import { useEvents } from "@/lib/api/hooks";
import { apiClient } from "@/lib/api/client";
import { formatDateTime, formatTimeAgo } from "@/lib/api/formatters";
import { Badge, BadgeVariant } from "@/components/common/Badge";
import { Button } from "@/components/common/Button";
import { SearchIcon, ExternalLinkIcon } from "@/components/common/Icons";

export default function AuditPage() {
  const [actorType, setActorType] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [selectedEventId, setSelectedEventId] = useState<string | null>(null);

  const { data: events, isLoading } = useEvents({
    actor_type: actorType === "all" ? undefined : actorType,
    q: searchQuery.trim() || undefined,
  });

  const filteredEvents = useMemo(() => {
    if (!events) return [];
    return events;
  }, [events]);

  return (
    <div className="flex flex-col gap-6 max-w-6xl w-full mx-auto pb-16">
      <Header
        title="Audit Log & Security Trail"
        subtitle="Chronological record of orchestrator runs, human gate decisions, and tool calls"
      >
        <a
          href={apiClient.getExportCsvUrl()}
          download="adlc-audit-events.csv"
          className="inline-flex items-center gap-1.5 min-h-[44px] px-3.5 py-1.5 rounded-control text-xs font-semibold bg-surface border border-border text-body hover:bg-neutralchip-bg transition-colors shadow-xs"
        >
          <span>Export CSV</span>
          <ExternalLinkIcon className="w-3.5 h-3.5 text-muted" />
        </a>
      </Header>

      {/* Filters bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 bg-surface p-4 rounded-card border border-border">
        {/* Search */}
        <div className="relative flex-1 min-w-[240px] max-w-md">
          <SearchIcon className="w-4 h-4 text-muted absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search action, source, or payload..."
            className="w-full text-xs pl-9 pr-3 py-2 rounded-control border border-border bg-[#FAFAF8] focus:bg-white focus:outline-none focus:ring-2 focus:ring-accent text-body"
          />
        </div>

        {/* Actor filter tabs */}
        <div className="flex gap-1 bg-[#FAFAF8] p-1 rounded-control border border-border">
          {(["all", "agent", "user", "system"] as const).map((a) => (
            <button
              key={a}
              type="button"
              onClick={() => setActorType(a)}
              className={`px-3 py-1 rounded text-xs capitalize transition-colors min-h-[30px] ${
                actorType === a
                  ? "bg-white text-body font-semibold shadow-xs"
                  : "text-muted hover:text-body"
              }`}
            >
              {a === "all" ? "All Actors" : a}
            </button>
          ))}
        </div>
      </div>

      {/* Events Table Card */}
      <section className="bg-surface border border-border rounded-card p-5 md:p-6 flex flex-col gap-4">
        <div className="flex items-center justify-between">
          <h2 className="font-heading font-semibold text-base text-body">
            Audit Records ({filteredEvents.length})
          </h2>
          <span className="text-xs text-muted">Immutable append-only events</span>
        </div>

        {isLoading ? (
          <div className="text-center py-12 text-xs text-muted">Loading audit records...</div>
        ) : filteredEvents.length === 0 ? (
          <div className="text-center py-12 text-xs text-muted">No audit events match your filters.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs border-collapse">
              <thead>
                <tr className="text-left text-muted border-b border-border">
                  <th className="pb-3 font-medium">Timestamp</th>
                  <th className="pb-3 font-medium">Actor</th>
                  <th className="pb-3 font-medium">Action</th>
                  <th className="pb-3 font-medium">Source</th>
                  <th className="pb-3 font-medium text-right">Payload Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#EEEEEA]">
                {filteredEvents.map((event) => {
                  let actorVariant: BadgeVariant = "neutral";
                  if (event.actor_type === "agent") actorVariant = "accent";
                  else if (event.actor_type === "user") actorVariant = "gate";
                  else if (event.actor_type === "system") actorVariant = "outline";

                  const isExpanded = selectedEventId === event.id;

                  return (
                    <React.Fragment key={event.id}>
                      <tr className="hover:bg-[#FAFAF8] transition-colors">
                        <td className="py-3 text-muted whitespace-nowrap">
                          <span className="font-mono text-body font-medium">{formatDateTime(event.created_at)}</span>
                          <span className="text-[11px] text-muted block">{formatTimeAgo(event.created_at)}</span>
                        </td>

                        <td className="py-3">
                          <div className="flex items-center gap-1.5">
                            <Badge variant={actorVariant} className="capitalize text-[10px]">
                              {event.actor_type}
                            </Badge>
                            <span className="font-mono text-[11px] text-muted truncate max-w-[120px]" title={event.actor_id}>
                              {event.actor_id.slice(0, 10)}…
                            </span>
                          </div>
                        </td>

                        <td className="py-3 font-mono font-semibold text-body">
                          {event.action}
                        </td>

                        <td className="py-3 text-muted font-mono text-[11px]">
                          {event.source}
                        </td>

                        <td className="py-3 text-right">
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => setSelectedEventId(isExpanded ? null : event.id)}
                            className="h-7 min-h-0 text-[11px] px-2 py-0"
                          >
                            {isExpanded ? "Hide JSON" : "Inspect JSON"}
                          </Button>
                        </td>
                      </tr>

                      {isExpanded && (
                        <tr>
                          <td colSpan={5} className="bg-[#F7F7F4] p-3 rounded-control border border-[#EEEEEA]">
                            <div className="flex flex-col gap-1.5">
                              <span className="text-[11px] font-semibold text-muted">Event Payload & Metadata</span>
                              <pre className="m-0 p-3 bg-white rounded border border-border font-mono text-[11px] text-[#2A2A30] overflow-x-auto leading-relaxed">
                                {JSON.stringify(
                                  {
                                    id: event.id,
                                    work_item_id: event.work_item_id,
                                    run_id: event.run_id,
                                    payload: event.payload,
                                  },
                                  null,
                                  2
                                )}
                              </pre>
                            </div>
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

