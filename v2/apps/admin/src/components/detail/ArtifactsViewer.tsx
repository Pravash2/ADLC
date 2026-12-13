"use client";

import React, { useState } from "react";
import { Markdown } from "@/components/common/Markdown";
import { Artifact } from "@/lib/api/schemas";
import { formatDateTime } from "@/lib/api/formatters";
import { Badge } from "@/components/common/Badge";
import { Button } from "@/components/common/Button";
import { CopyIcon, CheckIcon, FileTextIcon } from "@/components/common/Icons";

interface ArtifactsViewerProps {
  artifacts: Artifact[];
}

export function ArtifactsViewer({ artifacts }: ArtifactsViewerProps) {
  const [selectedIndex, setSelectedIndex] = useState(0);
  const [copied, setCopied] = useState(false);

  if (artifacts.length === 0) {
    return (
      <div className="bg-surface border border-border rounded-card p-6 flex flex-col items-center justify-center text-center gap-2">
        <FileTextIcon className="w-8 h-8 text-muted/50" />
        <h3 className="font-medium text-sm text-body">No Artifacts Yet</h3>
        <p className="text-xs text-muted max-w-sm">
          Artifacts such as specifications, plans, diffs, and test suites will appear here as the agent executes.
        </p>
      </div>
    );
  }

  const activeArtifact = artifacts[selectedIndex] || artifacts[0];

  const handleCopy = () => {
    if (activeArtifact?.content_md) {
      navigator.clipboard.writeText(activeArtifact.content_md);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };

  return (
    <div className="bg-surface border border-border rounded-card p-5 flex flex-col gap-4">
      {/* Header & Tabs */}
      <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-border">
        <div>
          <h2 className="font-heading font-semibold text-base text-body">Artifacts & Deliverables</h2>
          <p className="text-xs text-muted">Generated plans, specifications, diffs and test results</p>
        </div>

        <Button
          size="sm"
          variant="secondary"
          onClick={handleCopy}
          className="h-8 min-h-0 text-xs gap-1.5"
        >
          {copied ? <CheckIcon className="w-3.5 h-3.5 text-success" /> : <CopyIcon className="w-3.5 h-3.5" />}
          <span>{copied ? "Copied" : "Copy Markdown"}</span>
        </Button>
      </div>

      {/* Artifact selector pills */}
      <div className="flex flex-wrap gap-2">
        {artifacts.map((art, idx) => {
          const isSelected = idx === selectedIndex;
          return (
            <button
              key={art.id}
              type="button"
              onClick={() => setSelectedIndex(idx)}
              className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-control text-xs font-medium transition-all ${
                isSelected
                  ? "bg-accent-soft text-accent-text border border-accent/30 font-semibold"
                  : "bg-[#FAFAF8] text-muted hover:text-body border border-border"
              }`}
            >
              <span className="capitalize">{art.kind.replace("_", " ")}</span>
              <span className="text-[10px] bg-white/70 px-1 rounded border border-border/40">
                v{art.version}
              </span>
            </button>
          );
        })}
      </div>

      {/* Active artifact details bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 bg-[#FAFAF8] px-3.5 py-2 rounded-control border border-border text-xs">
        <div className="flex items-center gap-2">
          <Badge variant="accent" className="capitalize text-[11px]">
            {activeArtifact.kind.replace("_", " ")}
          </Badge>
          <span className="font-mono text-muted text-[11px]">v{activeArtifact.version}</span>
        </div>
        <div className="text-[11px] text-muted">
          Created: <span className="text-body font-medium">{formatDateTime(activeArtifact.created_at)}</span>
        </div>
      </div>

      {/* Eval report banner */}
      {activeArtifact.kind === "eval_report" && (
        <div className="bg-[#F0FDF4] border border-[#BBF7D0] rounded-card p-3.5 flex items-center justify-between text-xs">
          <div className="flex items-center gap-2.5">
            <span className="text-base" role="img" aria-label="balance scale">⚖️</span>
            <div>
              <p className="font-semibold text-[#166534]">Golden Evaluation & Regression Report</p>
              <p className="text-[11px] text-[#15803D]">Automated legal citation & statutory doctrine compliance</p>
            </div>
          </div>
          <Badge variant="success" className="text-[11px]">Validated</Badge>
        </div>
      )}

      {/* Markdown / Code viewer */}
      <div className="relative">
        <div className="p-4 bg-surface border border-[#EEEEEA] rounded-card max-h-[500px] overflow-y-auto">
          <Markdown source={activeArtifact.content_md ?? ""} />
        </div>
      </div>
    </div>
  );
}

