"use client";

import React from "react";
import Link from "next/link";
import { Header } from "@/components/layout/Header";
import { KanbanBoard } from "@/components/pipeline/KanbanBoard";
import { SetupStatusBanner } from "@/components/pipeline/SetupStatusBanner";
import { useWorkItems, useMetrics } from "@/lib/api/hooks";
import { useProject } from "@/lib/project";
import { SettingsIcon } from "@/components/common/Icons";

export default function PipelinePage() {
  const { project } = useProject();
  const service = project ?? undefined;
  const { data: workItems, isLoading, error } = useWorkItems(service ? { service } : undefined);
  const { data: metrics } = useMetrics("all", service);

  return (
    <div className="flex flex-col gap-6">
      <Header
        title="Pipeline"
        subtitle={project ? `Bugs in ${project}, from Jira` : "Bugs ADLC is working on, in every project"}
      >
        <Link
          href="/settings"
          className="inline-flex items-center gap-1.5 min-h-[38px] px-3.5 py-1.5 rounded-control text-xs font-semibold bg-surface border border-border text-body hover:bg-neutralchip-bg transition-colors shadow-xs"
        >
          <SettingsIcon className="w-3.5 h-3.5 text-muted" />
          <span>Settings</span>
        </Link>
      </Header>

      {/* Setup Status Banner */}
      <SetupStatusBanner />

      {isLoading ? (
        <div className="bg-surface border border-border rounded-card p-12 text-center text-muted text-sm">
          Loading pipeline board...
        </div>
      ) : error ? (
        <div className="bg-danger-soft border border-danger/20 text-danger-text rounded-card p-6 text-sm">
          Failed to load pipeline: {(error as Error).message}
        </div>
      ) : (
        <KanbanBoard initialItems={workItems || []} metrics={metrics} />
      )}
    </div>
  );
}
