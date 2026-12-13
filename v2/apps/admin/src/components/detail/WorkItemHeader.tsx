"use client";

import { HelpTip } from "@/components/common/HelpTip";
import React, { useState } from "react";
import Link from "next/link";
import { WorkItem } from "@/lib/api/schemas";
import { Badge, BadgeVariant } from "@/components/common/Badge";
import { Button } from "@/components/common/Button";
import {
  ArrowLeftIcon,
  ExternalLinkIcon,
  GitBranchIcon,
  PlayIcon,
  CopyIcon,
  CheckIcon,
} from "@/components/common/Icons";
import { StartRunModal } from "@/components/pipeline/StartRunModal";

interface WorkItemHeaderProps {
  item: WorkItem;
}

export function WorkItemHeader({ item }: WorkItemHeaderProps) {
  const [isStartRunOpen, setIsStartRunOpen] = useState(false);
  const [copiedBranch, setCopiedBranch] = useState(false);

  const handleCopyBranch = () => {
    if (item.branch_name) {
      navigator.clipboard.writeText(item.branch_name);
      setCopiedBranch(true);
      setTimeout(() => setCopiedBranch(false), 2000);
    }
  };

  const isWaitingApproval = item.status === "waiting_approval";
  const isRunning = item.status === "running";
  const isDone = item.status === "done";
  const isBlocked = item.status === "blocked";

  let statusBadgeVariant: BadgeVariant = "neutral";
  let statusText = item.status.replace("_", " ");

  if (isWaitingApproval) {
    statusBadgeVariant = "gate";
    statusText = "Needs review";
  } else if (isRunning) {
    statusBadgeVariant = "accent";
    statusText = "Running";
  } else if (isDone) {
    statusBadgeVariant = "success";
    statusText = "Completed";
  } else if (isBlocked) {
    statusBadgeVariant = "danger";
    statusText = "Blocked";
  }

  return (
    <div className="flex flex-col gap-4">
      {/* Top breadcrumb & external link */}
      <div className="flex items-center justify-between gap-2">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-muted hover:text-body transition-colors"
        >
          <ArrowLeftIcon className="w-3.5 h-3.5" />
          <span>Back to Pipeline</span>
        </Link>

        <div className="flex items-center gap-2">
          {item.external_url && (
            <a
              href={item.external_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 text-xs text-muted hover:text-accent font-medium transition-colors bg-surface px-2.5 py-1 rounded-control border border-border"
            >
              <span>Jira ({item.external_key})</span>
              <ExternalLinkIcon className="w-3.5 h-3.5" />
            </a>
          )}

          {item.trace_url && (
            <a
              href={item.trace_url}
              target="_blank"
              rel="noopener noreferrer"
              aria-label="Open trace in Langfuse"
              title="Every step of this ticket: time, model, tokens and cost"
              className="inline-flex items-center gap-1.5 text-xs text-muted hover:text-body font-medium transition-colors bg-surface px-2.5 py-1 rounded-control border border-border hover:border-border-strong"
            >
              <span>Trace</span>
              <ExternalLinkIcon className="w-3.5 h-3.5" />
            </a>
          )}

          {item.pr_url && (
            <a
              href={item.pr_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 text-xs text-accent-text hover:text-accent font-medium transition-colors bg-accent-soft px-2.5 py-1 rounded-control border border-accent/20"
            >
              <span>Pull request</span>
              <ExternalLinkIcon className="w-3.5 h-3.5" />
            </a>
          )}

          {!isRunning && item.status !== "done" && item.status !== "cancelled" && (
            <Button
              size="sm"
              variant="secondary"
              onClick={() => setIsStartRunOpen(true)}
              className="h-8 min-h-0 text-xs gap-1.5"
            >
              <PlayIcon className="w-3.5 h-3.5 text-accent" />
              <span>Start Run</span>
            </Button>
          )}
          {!isRunning && item.status !== "done" && item.status !== "cancelled" && (
            <HelpTip topic="startRun" label="Start Run" />
          )}
        </div>
      </div>

      {/* Main title & Badges */}
      <div className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-heading font-semibold text-base text-body font-mono">
            {item.external_key}
          </span>
          {item.epic && (
            <span className="bg-[#EAEAE5] text-[#4B4B53] px-2 py-0.5 rounded text-xs font-medium">
              {item.epic}
            </span>
          )}
          <Badge variant="outline" className="capitalize text-xs">
            Stage: {item.stage}
          </Badge>
          <Badge variant={statusBadgeVariant} className="text-xs">
            {isRunning && (
              <span className="w-1.5 h-1.5 rounded-full bg-accent animate-pulse mr-0.5" />
            )}
            {statusText}
          </Badge>
          {item.story_points && (
            <span className="bg-[#EFEFEC] text-[#4B4B53] px-2 py-0.5 rounded text-xs font-medium">
              {item.story_points} pts
            </span>
          )}
        </div>

        <h1 className="font-heading font-semibold text-2xl text-body tracking-tight leading-snug">
          {item.title}
        </h1>
      </div>

      {/* Metadata bar: Repo & Branch */}
      <div className="flex flex-wrap items-center gap-4 text-xs text-muted pt-2 border-t border-border">
        <div className="flex items-center gap-1.5">
          <span className="text-muted">Repository:</span>
          <span className="font-mono text-body font-medium">{item.repo}</span>
        </div>

        {item.ships_as && (
          <div className="flex items-center gap-1.5">
            <span className="text-muted">Ships as:</span>
            <span className="text-body font-medium">{item.ships_as}</span>
          </div>
        )}

        {!item.pr_url && item.patch_file && (
          <div className="flex items-center gap-1.5">
            <span className="text-muted">Fix:</span>
            <span className="font-mono text-body text-[11px]" title="No GitHub token: ADLC wrote a patch file instead of a pull request">
              v2/prs/{item.patch_file}
            </span>
          </div>
        )}

        {item.branch_name && (
          <div className="flex items-center gap-1.5 bg-[#FAFAF8] px-2 py-1 rounded border border-border">
            <GitBranchIcon className="w-3.5 h-3.5 text-muted shrink-0" />
            <span className="font-mono text-body text-[11px] font-medium">{item.branch_name}</span>
            <button
              type="button"
              onClick={handleCopyBranch}
              className="text-muted hover:text-body ml-1 p-0.5 transition-colors"
              title="Copy branch name"
            >
              {copiedBranch ? (
                <CheckIcon className="w-3.5 h-3.5 text-success" />
              ) : (
                <CopyIcon className="w-3.5 h-3.5" />
              )}
            </button>
          </div>
        )}

        <div className="flex items-center gap-1.5 ml-auto">
          <span>Sprint:</span>
          <span className="font-medium text-body">{item.sprint}</span>
        </div>
      </div>

      {isStartRunOpen && (
        <StartRunModal
          workItems={[item]}
          isOpen={isStartRunOpen}
          onClose={() => setIsStartRunOpen(false)}
        />
      )}
    </div>
  );
}
