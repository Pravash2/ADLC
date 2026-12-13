"use client";

import { HelpTip } from "@/components/common/HelpTip";
import React, { useState, useMemo } from "react";
import { WorkItem, MetricsResponse } from "@/lib/api/schemas";
import { KanbanColumn } from "./KanbanColumn";
import { StatTiles } from "./StatTiles";
import { PipelineFlowBanner } from "./PipelineFlowBanner";
import { StartRunModal } from "./StartRunModal";
import { Button } from "@/components/common/Button";
import { SearchIcon, SyncIcon, PlayIcon } from "@/components/common/Icons";
import { useSetupStatus, useSyncJira } from "@/lib/api/hooks";

interface KanbanBoardProps {
  initialItems: WorkItem[];
  metrics?: MetricsResponse;
}

// What an empty column means, so an empty board teaches the flow instead of saying "No items".
const EMPTY_HINTS: Record<string, string> = {
  plan: "The agent reads the logs and code here",
  "spec-gate": "Nothing waiting for you",
  build: "Fixes are written in a sandbox here",
  test: "Tests and lint run here",
  "merge-gate": "No fix waiting for review",
  done: "Finished tickets land here",
};

export function KanbanBoard({ initialItems, metrics }: KanbanBoardProps) {
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedEpic, setSelectedEpic] = useState("all");
  const [isStartRunOpen, setIsStartRunOpen] = useState(false);
  const [syncMessage, setSyncMessage] = useState<string | null>(null);

  const syncJiraMutation = useSyncJira();

  // Extract unique epics for filtering
  const epics = useMemo(() => {
    const set = new Set<string>();
    initialItems.forEach((i) => {
      if (i.epic) set.add(i.epic);
    });
    return Array.from(set);
  }, [initialItems]);

  // Apply filters
  const filteredItems = useMemo(() => {
    return initialItems.filter((item) => {
      const matchesSearch =
        searchQuery.trim() === "" ||
        item.title.toLowerCase().includes(searchQuery.toLowerCase()) ||
        item.external_key.toLowerCase().includes(searchQuery.toLowerCase()) ||
        item.description.toLowerCase().includes(searchQuery.toLowerCase());

      const matchesEpic = selectedEpic === "all" || item.epic === selectedEpic;

      return matchesSearch && matchesEpic;
    });
  }, [initialItems, searchQuery, selectedEpic]);

  const { data: setup } = useSetupStatus();
  const readyHint = setup?.intake_label
    ? `Add the label ${setup.intake_label} to a Jira bug, then press Sync Jira`
    : "Label a Jira bug for ADLC, then press Sync Jira";

  // Distribute items into 7 columns
  const columns = useMemo(() => {
    return [
      {
        id: "ready",
        title: "Ready",
        isGate: false,
        items: filteredItems.filter((i) => i.stage === "plan" && i.status === "queued"),
      },
      {
        id: "plan",
        title: "Analysing",
        isGate: false,
        items: filteredItems.filter(
          (i) => i.stage === "plan" && (i.status === "running" || i.status === "blocked")
        ),
      },
      {
        id: "spec-gate",
        title: "Review analysis",
        isGate: true,
        items: filteredItems.filter(
          (i) => i.stage === "plan" && i.status === "waiting_approval"
        ),
      },
      {
        id: "build",
        title: "Fixing",
        isGate: false,
        items: filteredItems.filter((i) => i.stage === "build"),
      },
      {
        id: "test",
        title: "Checking",
        isGate: false,
        items: filteredItems.filter((i) => i.stage === "test" && i.status !== "waiting_approval"),
      },
      {
        id: "merge-gate",
        title: "Review fix",
        isGate: true,
        items: filteredItems.filter(
          (i) => (i.stage === "test" || i.stage === "release") && i.status === "waiting_approval"
        ),
      },
      {
        id: "done",
        title: "Done",
        isGate: false,
        items: filteredItems.filter((i) => i.status === "done"),
      },
    ];
  }, [filteredItems]);

  const handleSyncJira = async () => {
    try {
      const res = await syncJiraMutation.mutateAsync();
      setSyncMessage(`Synced with Jira: ${res.created} created, ${res.updated} updated`);
      setTimeout(() => setSyncMessage(null), 4000);
    } catch {
      setSyncMessage("Failed to sync with Jira");
      setTimeout(() => setSyncMessage(null), 4000);
    }
  };

  return (
    <div className="flex flex-col gap-5">
      {/* 4 Stat Tiles */}
      <StatTiles items={initialItems} metrics={metrics} />

      {/* End-to-end Flow Banner */}
      <PipelineFlowBanner />

      {/* Sync feedback notification */}
      {syncMessage && (
        <div className="bg-success-soft text-success-text border border-[#BBE5CD] px-4 py-2.5 rounded-control text-xs font-medium flex items-center justify-between">
          <span>{syncMessage}</span>
          <button
            type="button"
            onClick={() => setSyncMessage(null)}
            className="text-success-text hover:opacity-75 font-bold"
          >
            ✕
          </button>
        </div>
      )}

      {/* Filters & Action Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 bg-surface border border-border rounded-card p-3">
        <div className="flex flex-wrap items-center gap-3 flex-1 min-w-[280px]">
          {/* Search box */}
          <div className="relative flex-1 min-w-[200px] max-w-sm">
            <SearchIcon className="w-4 h-4 text-muted absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              placeholder="Search key or title..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full min-h-[44px] pl-9 pr-3 py-2 border border-border rounded-control bg-background text-body text-xs focus-visible:outline-2 focus-visible:outline-accent"
              aria-label="Search work items"
            />
          </div>

          {/* Epic Filter */}
          {epics.length > 0 && (
          <div className="flex items-center gap-1.5">
            <label htmlFor="epic-filter" className="text-xs text-muted font-medium shrink-0">
              Epic:
            </label>
            <select
              id="epic-filter"
              value={selectedEpic}
              onChange={(e) => setSelectedEpic(e.target.value)}
              className="min-h-[44px] px-3 border border-border rounded-control bg-background text-body text-xs focus-visible:outline-2 focus-visible:outline-accent"
            >
              <option value="all">All Epics</option>
              {epics.map((epic) => (
                <option key={epic} value={epic}>
                  {epic}
                </option>
              ))}
            </select>
          </div>
          )}
        </div>

        {/* Action Buttons */}
        <div className="flex items-center gap-2">
          <Button
            variant="secondary"
            size="sm"
            onClick={handleSyncJira}
            disabled={syncJiraMutation.isPending}
            title="Sync tickets from Jira"
          >
            <SyncIcon
              className={`w-3.5 h-3.5 text-muted ${
                syncJiraMutation.isPending ? "animate-spin" : ""
              }`}
            />
            <span>{syncJiraMutation.isPending ? "Syncing..." : "Sync Jira"}</span>
          </Button>
          <HelpTip topic="syncJira" label="Sync Jira" />

          <Button
            variant="primary"
            size="sm"
            onClick={() => setIsStartRunOpen(true)}
            title="Start a new agent run"
          >
            <PlayIcon className="w-3.5 h-3.5 text-white" />
            <span>Start run</span>
          </Button>
          <HelpTip topic="startRun" label="Start run" />
        </div>
      </div>

      {/* The board: columns wrap onto a second row instead of scrolling sideways */}
      <div
        className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 2xl:grid-cols-7 gap-3 pb-4 pt-1"
        role="region"
        aria-label="Pipeline Kanban Board"
      >
        {columns.map((col) => (
          <KanbanColumn
            key={col.id}
            id={col.id}
            title={col.title}
            items={col.items}
            isGate={col.isGate}
            emptyHint={col.id === "ready" ? readyHint : EMPTY_HINTS[col.id]}
          />
        ))}
      </div>

      {/* Start Run Modal */}
      <StartRunModal
        isOpen={isStartRunOpen}
        onClose={() => setIsStartRunOpen(false)}
        workItems={initialItems}
      />
    </div>
  );
}
