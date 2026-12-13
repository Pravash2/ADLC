"use client";

import React, { useState } from "react";
import { Header } from "@/components/layout/Header";
import { Badge } from "@/components/common/Badge";
import { Button } from "@/components/common/Button";
import { useAgents, useSkillsAndTools } from "@/lib/api/hooks";
import { useProject } from "@/lib/project";
import { formatMoney } from "@/lib/api/formatters";
import { CheckIcon, CopyIcon, AgentsIcon } from "@/components/common/Icons";

export default function AgentsPage() {
  const { data: agents } = useAgents();
  // the sidebar's project picks the service; "All projects" shows the first one
  const { project, setProject } = useProject();
  const service = project ?? undefined;
  const { data: overview, isLoading, error } = useSkillsAndTools(service);
  const [chosenFile, setChosenFile] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const skills = overview?.skills ?? [];
  const selectedSkill = skills.find((s) => s.file === chosenFile) ?? skills[0];

  const handleCopySkill = () => {
    if (!selectedSkill) return;
    navigator.clipboard.writeText(selectedSkill.body);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="flex flex-col gap-6 max-w-6xl w-full mx-auto pb-16">
      <Header
        title="Skills and Tools"
        subtitle="What the agent can see, the plan it follows, and the fix patterns it knows"
      />

      {overview && (
        <div className="flex items-center gap-1.5">
          <label htmlFor="service-picker" className="text-xs text-muted font-medium shrink-0">
            Service:
          </label>
          <select
            id="service-picker"
            value={overview.service}
            onChange={(e) => {
              setProject(e.target.value);
              setChosenFile(null);
            }}
            className="min-h-[44px] px-3 border border-border rounded-control bg-background text-body text-xs focus-visible:outline-2 focus-visible:outline-accent"
          >
            {overview.services.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
        </div>
      )}
      {isLoading && <p className="text-xs text-muted">Loading...</p>}
      {error && (
        <p role="alert" className="text-xs text-danger">
          Could not load this page: {error.message}
        </p>
      )}

      {/* 2-Column: Investigation Plan & MCP Connections */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-start">
        {/* Investigation Plan Card */}
        <section className="bg-surface border border-border rounded-card p-5 md:p-6 flex flex-col gap-3">
          <div>
            <h2 className="font-heading font-semibold text-base text-body">Investigation Plan</h2>
            <p className="text-xs text-muted">The steps every ticket for this service goes through, from its own settings</p>
          </div>

          <ol className="flex flex-col gap-2 m-0 p-0 list-none">
            {(overview?.plan ?? []).map((step) => (
              <li
                key={step.n}
                className="flex items-start gap-3 p-3 rounded-control border border-[#EEEEEA] bg-[#FAFAF8]"
              >
                <span className="w-6 h-6 rounded-full bg-accent-soft text-accent-text flex items-center justify-center text-xs font-semibold shrink-0">
                  {step.n}
                </span>
                <div className="flex flex-col min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-xs text-body">{step.name}</span>
                    <span className="text-[10px] bg-white px-1.5 py-0.5 rounded border border-border text-muted font-mono">
                      {step.tag}
                    </span>
                  </div>
                  <span className="text-xs text-muted mt-0.5">{step.detail}</span>
                </div>
              </li>
            ))}
          </ol>
        </section>

        {/* MCP Connections Card */}
        <section className="bg-surface border border-border rounded-card p-5 md:p-6 flex flex-col gap-3">
          <div>
            <h2 className="font-heading font-semibold text-base text-body">Tools and Connections</h2>
            <p className="text-xs text-muted">What this service uses. “Configured” means the settings are present, not that a live check passed.</p>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-xs border-collapse">
              <thead>
                <tr className="text-left text-muted border-b border-border">
                  <th className="pb-2 font-medium">Server</th>
                  <th className="pb-2 font-medium">Used for</th>
                  <th className="pb-2 font-medium">Access</th>
                  <th className="pb-2 font-medium text-right">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#EEEEEA]">
                {(overview?.connections ?? []).map((mcp) => (
                  <tr key={mcp.name} className="hover:bg-[#FAFAF8]">
                    <td className="py-2.5 font-semibold text-body">{mcp.name}</td>
                    <td className="py-2.5 text-muted max-w-[200px] truncate">{mcp.used_for}</td>
                    <td className="py-2.5">
                      <span className="bg-[#EFEFEC] text-[#4B4B53] px-1.5 py-0.5 rounded text-[10px] font-medium">
                        {mcp.access}
                      </span>
                    </td>
                    <td
                      className={`py-2.5 text-right font-semibold text-[11px] ${
                        mcp.status === "Configured"
                          ? "text-success"
                          : mcp.status === "Not set up"
                            ? "text-danger"
                            : "text-muted"
                      }`}
                    >
                      {mcp.status}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      {/* Skill Files Section */}
      <section className="bg-surface border border-border rounded-card p-5 md:p-6 flex flex-col gap-4">
        <div>
          <h2 className="font-heading font-semibold text-base text-body">Skill Files (Markdown Fix Patterns)</h2>
          <p className="text-xs text-muted">
            Markdown files in skills/{overview?.service ?? "<service>"}/. The fix agent reads them when it writes a fix.
          </p>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-start">
          {skills.length === 0 && !isLoading && (
            <p className="text-xs text-muted lg:col-span-2 m-0">
              No skill files yet for this service. Add a markdown file to skills/{overview?.service ?? "<service>"}/.
            </p>
          )}
          {/* Table */}
          <div className="overflow-x-auto" hidden={skills.length === 0}>
            <table className="w-full text-xs border-collapse">
              <thead>
                <tr className="text-left text-muted border-b border-border">
                  <th className="pb-2 font-medium">Skill</th>
                  <th className="pb-2 font-medium">Updated</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#EEEEEA]">
                {skills.map((skill) => {
                  const isSelected = skill.file === selectedSkill?.file;
                  return (
                    <tr
                      key={skill.file}
                      className={`cursor-pointer transition-colors ${
                        isSelected ? "bg-accent-soft/50" : "hover:bg-[#FAFAF8]"
                      }`}
                      onClick={() => setChosenFile(skill.file)}
                    >
                      <td className="py-2.5">
                        <button
                          type="button"
                          className="font-mono text-xs font-semibold text-accent hover:underline text-left"
                        >
                          {skill.file}
                        </button>
                      </td>
                      <td className="py-2.5 text-muted">{skill.updated}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Viewer */}
          <div className="flex flex-col gap-2" hidden={!selectedSkill}>
            <div className="flex items-center justify-between">
              <span className="font-mono text-xs font-semibold text-body">{selectedSkill?.file}</span>
              <Button
                size="sm"
                variant="secondary"
                onClick={handleCopySkill}
                className="h-7 min-h-0 text-[11px] gap-1 px-2.5"
              >
                {copied ? <CheckIcon className="w-3 h-3 text-success" /> : <CopyIcon className="w-3 h-3" />}
                <span>{copied ? "Copied" : "Copy Skill"}</span>
              </Button>
            </div>
            <pre className="m-0 p-4 bg-[#F7F7F4] border border-[#EEEEEA] rounded-card font-mono text-xs leading-relaxed text-[#2A2A30] overflow-x-auto whitespace-pre-wrap max-h-[340px] overflow-y-auto">
              {selectedSkill?.body}
            </pre>
          </div>
        </div>
      </section>

      {/* Active Agent Configurations */}
      {agents && agents.length > 0 && (
        <section className="bg-surface border border-border rounded-card p-5 md:p-6 flex flex-col gap-4">
          <div>
            <h2 className="font-heading font-semibold text-base text-body">Configured Agents ({agents.length})</h2>
            <p className="text-xs text-muted">Agent models and tool allowances by pipeline stage</p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
            {agents.map((agent) => (
              <div key={agent.id} className="p-4 rounded-card border border-border bg-[#FAFAF8] flex flex-col gap-2">
                <div className="flex items-center justify-between">
                  <Badge variant="outline" className="capitalize text-[10px]">
                    Stage: {agent.stage}
                  </Badge>
                  <span className="text-[10px] text-muted font-mono">v{agent.version}</span>
                </div>
                <h3 className="font-semibold text-sm text-body">{agent.name}</h3>
                <span className="font-mono text-xs text-muted truncate">{agent.model}</span>
                <div className="flex items-center justify-between text-xs text-muted pt-2 border-t border-border mt-1">
                  <span>Cap: {formatMoney(agent.cost_limit_usd)}</span>
                  <span>{agent.max_steps} max steps</span>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}

