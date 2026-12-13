"use client";

import React from "react";
import { Markdown } from "@/components/common/Markdown";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useWorkItemDetail } from "@/lib/api/hooks";
import { WorkItemHeader } from "@/components/detail/WorkItemHeader";
import { ApprovalPanel } from "@/components/detail/ApprovalPanel";
import { CostBudgetCard } from "@/components/detail/CostBudgetCard";
import { ArtifactsViewer } from "@/components/detail/ArtifactsViewer";
import { RunsList } from "@/components/detail/RunsList";
import { ApprovalsHistory } from "@/components/detail/ApprovalsHistory";
import { ArrowLeftIcon } from "@/components/common/Icons";

export default function WorkItemDetailPage() {
  const params = useParams();
  const id = Array.isArray(params?.id) ? params.id[0] : (params?.id as string);

  const { data: detail, isLoading, error } = useWorkItemDetail(id);

  if (isLoading) {
    return (
      <div className="flex flex-col gap-6 animate-pulse">
        <div className="h-6 w-32 bg-border/40 rounded" />
        <div className="h-24 bg-surface border border-border rounded-card" />
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <div className="lg:col-span-2 h-96 bg-surface border border-border rounded-card" />
          <div className="h-96 bg-surface border border-border rounded-card" />
        </div>
      </div>
    );
  }

  if (error || !detail) {
    return (
      <div className="flex flex-col items-center justify-center min-h-[50vh] gap-4">
        <div className="bg-danger-soft border border-danger/20 text-danger-text rounded-card p-6 text-center max-w-md">
          <h2 className="font-heading font-semibold text-lg mb-1">Ticket Not Found</h2>
          <p className="text-xs text-muted mb-4">
            {(error as Error)?.message || "The requested work item could not be retrieved from the API."}
          </p>
          <Link
            href="/"
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-accent hover:underline"
          >
            <ArrowLeftIcon className="w-3.5 h-3.5" />
            <span>Return to Pipeline</span>
          </Link>
        </div>
      </div>
    );
  }

  const { item, runs, artifacts, approvals } = detail;

  return (
    <div className="flex flex-col gap-6 pb-12">
      {/* Top Header Card */}
      <div className="bg-surface border border-border rounded-card p-6">
        <WorkItemHeader item={item} />
      </div>

      {/* Human Gate Action Banner (if waiting approval) */}
      <ApprovalPanel item={item} runs={runs} artifacts={artifacts} />

      {/* 2-Column Main Content Layout */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 items-start">
        {/* Left Column (2 cols wide on desktop): Description, Artifacts, Approvals */}
        <div className="lg:col-span-2 flex flex-col gap-6">
          {/* Ticket Description */}
          <div className="bg-surface border border-border rounded-card p-5 flex flex-col gap-2.5">
            <h2 className="font-heading font-semibold text-base text-body">Description</h2>
            <div className="bg-[#FAFAF8] p-4 rounded-control border border-border">
              <Markdown source={item.description || "No description."} />
            </div>
          </div>

          {/* Artifacts Viewer */}
          <ArtifactsViewer artifacts={artifacts} />

          {/* Approvals History */}
          <ApprovalsHistory approvals={approvals} />
        </div>

        {/* Right Column (1 col wide): Budget Card & Runs History */}
        <div className="flex flex-col gap-6">
          <CostBudgetCard
            totalCostUsd={item.total_cost_usd}
            costLimitUsd={item.cost_limit_usd}
          />

          <RunsList runs={runs} />
        </div>
      </div>
    </div>
  );
}

