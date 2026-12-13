"use client";

import React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Header } from "@/components/layout/Header";
import { useProjects } from "@/lib/api/hooks";
import { useProject } from "@/lib/project";
import { formatMoney } from "@/lib/api/formatters";
import { Badge } from "@/components/common/Badge";
import type { Project } from "@/lib/api/schemas";

function Count({ label, value, strong = false }: { label: string; value: number; strong?: boolean }) {
  return (
    <div className="flex flex-col">
      <span className={`font-heading font-semibold text-xl ${strong && value > 0 ? "text-gate" : "text-body"}`}>
        {value}
      </span>
      <span className="text-[11px] text-muted">{label}</span>
    </div>
  );
}

function ProjectCard({ project, onOpen }: { project: Project; onOpen: () => void }) {
  return (
    <button
      type="button"
      onClick={onOpen}
      aria-label={`Open ${project.name}`}
      className="text-left bg-surface border border-border hover:border-border-strong rounded-card p-5 flex flex-col gap-4 transition-colors"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="font-heading font-semibold text-base text-body">{project.name}</h2>
          <p className="text-xs text-muted font-mono truncate">{project.repo}</p>
        </div>
        {project.setup_problem ? (
          <Badge variant="neutral" className="text-[10px] shrink-0">Not set up</Badge>
        ) : (
          <Badge variant="success" className="text-[10px] shrink-0">Ready</Badge>
        )}
      </div>

      <div className="grid grid-cols-4 gap-2">
        <Count label="waiting for you" value={project.waiting_for_you} strong />
        <Count label="running" value={project.running} />
        <Count label="done" value={project.done} />
        <Count label="tickets" value={project.tickets} />
      </div>

      <div className="flex flex-col gap-1 text-xs text-muted border-t border-border pt-3">
        <span>Spent so far: <span className="text-body font-medium">{formatMoney(project.spent_usd)}</span></span>
        {project.ships_as && <span>Ships as: {project.ships_as}</span>}
        {project.setup_problem && <span className="text-danger">{project.setup_problem}</span>}
      </div>
    </button>
  );
}

// Home: every project at a glance. Opening one makes the whole dashboard show only it.
export default function ProjectsPage() {
  const { data: projects, isLoading, error } = useProjects();
  const { setProject } = useProject();
  const router = useRouter();

  const open = (name: string) => {
    setProject(name);
    router.push("/");
  };

  return (
    <div className="flex flex-col gap-6 max-w-6xl w-full mx-auto pb-16">
      <div className="flex items-end justify-between gap-4">
        <Header title="Projects" subtitle="Each repo ADLC can fix. Open one to see only its tickets." />
        <Link href="/projects/new" className="shrink-0 bg-accent text-white text-sm font-medium rounded-control px-4 py-2 hover:opacity-90">
          Add project
        </Link>
      </div>

      {isLoading && <p className="text-sm text-muted">Loading projects…</p>}
      {error && <p className="text-sm text-danger">Could not load projects: {(error as Error).message}</p>}

      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
        {projects?.map((p) => (
          <ProjectCard key={p.name} project={p} onOpen={() => open(p.name)} />
        ))}
      </div>

      {projects?.length === 0 && (
        <p className="text-sm text-muted">
          No projects yet. Use <Link href="/projects/new" className="underline">Add project</Link>.
        </p>
      )}
      <p className="text-xs text-muted">
        A ticket joins a project once the agent has sorted it. Until then it shows only under All projects.
      </p>
    </div>
  );
}
