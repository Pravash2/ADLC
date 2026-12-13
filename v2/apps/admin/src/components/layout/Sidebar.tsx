"use client";

import { TOUR_EVENT } from "@/components/common/Tour";
import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  AdlcLogoIcon,
  PipelineIcon,
  AgentsIcon,
  MetricsIcon,
  ShieldCheckIcon,
  GitBranchIcon,
  AuditIcon,
  ChevronDownIcon,
  SettingsIcon,
} from "@/components/common/Icons";
import { useAuthStatus, useCurrentUser, useProjects } from "@/lib/api/hooks";
import { apiClient } from "@/lib/api/client";
import { useProject } from "@/lib/project";

export function Sidebar() {
  const pathname = usePathname();
  const { data: user, isLoading } = useCurrentUser();
  const { data: projects } = useProjects();
  const { data: auth } = useAuthStatus();
  const { project, setProject } = useProject();
  const current = projects?.find((p) => p.name === project);

  const navItems = [
    { href: "/projects", label: "Projects", icon: GitBranchIcon },
    { href: "/", label: "Pipeline", icon: PipelineIcon, exact: true },
    { href: "/settings", label: "Settings", icon: SettingsIcon },
    { href: "/agents", label: "Agents", icon: AgentsIcon },
    { href: "/metrics", label: "Metrics", icon: MetricsIcon },
    { href: "/learning", label: "Learning", icon: AgentsIcon },
    { href: "/health", label: "Health", icon: ShieldCheckIcon },
    { href: "/audit", label: "Audit log", icon: AuditIcon },
  ];

  const getInitial = (name?: string) => {
    return name ? name.trim().charAt(0).toUpperCase() : "P";
  };

  if (pathname === "/login") return null; // the login page stands alone

  return (
    <nav
      aria-label="Main"
      className="w-full md:w-[232px] shrink-0 bg-surface border-b md:border-b-0 md:border-r border-border p-5 flex flex-col gap-5 min-h-full"
    >
      {/* Brand Header */}
      <div className="flex items-center gap-2.5 px-2">
        <div className="w-[30px] h-[30px] rounded-control bg-body text-surface flex items-center justify-center shrink-0">
          <AdlcLogoIcon className="w-4 h-4 text-white" />
        </div>
        <div className="flex flex-col min-w-0">
          <span className="font-heading font-semibold text-[16px] text-body tracking-tight leading-tight">
            ADLC
          </span>
          <span className="text-[12px] text-muted truncate">Agentic Dev Cycle</span>
        </div>
      </div>

      {/* Project Switcher */}
      <div className="relative">
        <label htmlFor="project-switcher" className="sr-only">
          Project
        </label>
        <select
          id="project-switcher"
          value={project ?? ""}
          onChange={(e) => setProject(e.target.value || null)}
          className="appearance-none w-full min-h-[44px] pl-3 pr-8 py-2 border border-border rounded-control bg-[#FAFAF8] text-body text-xs font-semibold hover:bg-neutralchip-bg transition-colors cursor-pointer"
        >
          <option value="">All projects</option>
          {projects?.map((p) => (
            <option key={p.name} value={p.name}>
              {p.name}
            </option>
          ))}
        </select>
        <ChevronDownIcon className="w-4 h-4 text-muted absolute right-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
        <span className="block text-[11px] text-muted truncate px-1 pt-1">
          {current ? current.repo : "Every repo in adlc.yaml"}
        </span>
      </div>

      {/* Navigation Links */}
      <div className="flex flex-col gap-1" role="list">
        {navItems.map((item) => {
          const isActive = item.exact
            ? pathname === item.href
            : pathname.startsWith(item.href);
          const Icon = item.icon;

          return (
            <Link
              key={item.href}
              href={item.href}
              role="listitem"
              aria-current={isActive ? "page" : undefined}
              className={`flex items-center gap-2.5 min-h-[44px] px-3 rounded-control text-sm font-medium transition-colors ${
                isActive
                  ? "bg-accent-soft text-accent-text font-semibold"
                  : "text-[#3A3A40] hover:bg-background hover:text-body"
              }`}
            >
              <Icon className="w-4 h-4 shrink-0" />
              <span className="flex-1">{item.label}</span>
            </Link>
          );
        })}
      </div>

      <div className="flex-grow" />

      <button
        type="button"
        onClick={() => window.dispatchEvent(new Event(TOUR_EVENT))}
        className="text-left text-xs text-muted hover:text-body px-3 py-2 rounded-control hover:bg-neutralchip-bg"
      >
        Take the tour
      </button>

      {/* User profile at bottom */}
      <Link
        href="/account"
        aria-label="Your account"
        className="flex items-center gap-2.5 pt-3 border-t border-border px-2 hover:opacity-80"
      >
        <div className="w-8 h-8 rounded-full bg-accent-soft text-accent-text flex items-center justify-center font-semibold text-xs shrink-0">
          {isLoading ? "…" : getInitial(user?.name)}
        </div>
        <div className="flex flex-col min-w-0">
          <span className="font-medium text-xs text-body truncate">
            {isLoading ? "Loading..." : user?.name || "Unknown"}
          </span>
          <span className="text-[11px] text-muted capitalize truncate">
            {isLoading ? "Role..." : user?.role || "approver"}
          </span>
        </div>
      </Link>
      {auth?.mode === "off" && (
        <p className="text-[11px] text-muted px-3" title="Set ADLC_LOGIN=password in v2/.env to ask for a sign-in">
          Single-user mode: no sign-in
        </p>
      )}
      {auth?.mode === "password" && (
        <button
          type="button"
          onClick={async () => {
            await apiClient.logout();
            window.location.assign("/login");
          }}
          className="text-left text-xs text-muted hover:text-body px-3 py-1.5"
        >
          Sign out
        </button>
      )}
    </nav>
  );
}

