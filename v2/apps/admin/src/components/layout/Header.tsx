"use client";

import React from "react";
import { Badge } from "@/components/common/Badge";
import { useCurrentUser } from "@/lib/api/hooks";
import { Role } from "@/lib/api/schemas";

interface HeaderProps {
  title: string;
  subtitle?: string;
  children?: React.ReactNode;
}

export function Header({ title, subtitle, children }: HeaderProps) {
  const { data: user, setRole } = useCurrentUser();
  const isMock = process.env.NEXT_PUBLIC_API_MODE === "mock" || !process.env.NEXT_PUBLIC_API_MODE;

  return (
    <header className="flex flex-wrap items-end justify-between gap-4 pb-2 border-b border-border/50">
      <div className="flex flex-col gap-1 min-w-0">
        <div className="flex items-center gap-2 text-xs text-muted">
          {subtitle && <span>{subtitle}</span>}
          {isMock && (
            <Badge variant="neutral" className="bg-[#EAEAE5] text-[#4B4B53] text-[11px] font-semibold py-0.5 px-1.5">
              Sample data
            </Badge>
          )}
        </div>
        <h1 className="text-2xl md:text-3xl font-heading font-semibold tracking-tight text-body">
          {title}
        </h1>
      </div>

      <div className="flex items-center flex-wrap gap-3">
        {/* Mock Role Switcher for instant role verification */}
        {isMock && user && (
          <div className="flex items-center gap-1.5 bg-surface border border-border px-2 py-1 rounded-control text-xs">
            <span className="text-muted font-medium text-[11px]">Role:</span>
            {(["admin", "approver", "viewer"] as Role[]).map((r) => (
              <button
                key={r}
                type="button"
                onClick={() => setRole(r)}
                aria-pressed={user.role === r}
                className={`px-2 py-1 rounded text-xs capitalize transition-colors min-h-[30px] ${
                  user.role === r
                    ? "bg-accent-soft text-accent-text font-semibold"
                    : "text-muted hover:text-body"
                }`}
              >
                {r}
              </button>
            ))}
          </div>
        )}

        {children}
      </div>
    </header>
  );
}

