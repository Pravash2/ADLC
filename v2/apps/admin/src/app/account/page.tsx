"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { Header } from "@/components/layout/Header";
import { Button } from "@/components/common/Button";
import { apiClient } from "@/lib/api/client";
import { useAuthStatus } from "@/lib/api/hooks";

export default function AccountPage() {
  const { data: status } = useAuthStatus();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const router = useRouter();
  const queryClient = useQueryClient();

  if (status?.mode === "off") {
    return (
      <div className="flex flex-col gap-6 max-w-xl w-full mx-auto">
        <Header title="Account" subtitle="Login is off: this dashboard is single-user." />
        <p className="text-sm text-muted">
          To ask for an email and password, add people with <code className="font-mono">uv run adlc user add</code>,
          set <code className="font-mono">ADLC_LOGIN=password</code> in v2/.env and restart the API.
        </p>
      </div>
    );
  }

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (next !== again) {
      setMessage({ ok: false, text: "The new passwords do not match" });
      return;
    }
    try {
      await apiClient.changePassword(current, next);
      setMessage({ ok: true, text: "Password changed" });
      setCurrent("");
      setNext("");
      setAgain("");
      await queryClient.invalidateQueries();
    } catch (err) {
      setMessage({ ok: false, text: (err as { detail?: string }).detail ?? (err as Error).message });
    }
  };

  const signOut = async () => {
    await apiClient.logout();
    queryClient.clear();
    router.replace("/login");
  };

  const field =
    "min-h-[40px] px-3 border border-border rounded-control bg-background text-body text-sm focus-visible:outline-2 focus-visible:outline-accent";

  return (
    <div className="flex flex-col gap-6 max-w-xl w-full mx-auto">
      <Header title="Account" subtitle={status?.user ? `${status.user.name} · ${status.user.email} · ${status.user.role}` : ""} />
      {status?.must_change && (
        <p role="status" className="bg-gate-soft border border-[#FBD1B7] text-gate-text rounded-card p-4 text-sm">
          You signed in with a temporary password. Choose your own to continue.
        </p>
      )}
      <form onSubmit={submit} className="bg-surface border border-border rounded-card p-5 flex flex-col gap-3" aria-label="Change password">
        <h2 className="font-heading font-semibold text-base text-body">Change password</h2>
        <label className="flex flex-col gap-1 text-xs font-medium">
          Current password
          <input className={field} type="password" autoComplete="current-password" required value={current} onChange={(e) => setCurrent(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1 text-xs font-medium">
          New password (12+ characters)
          <input className={field} type="password" autoComplete="new-password" required value={next} onChange={(e) => setNext(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1 text-xs font-medium">
          New password again
          <input className={field} type="password" autoComplete="new-password" required value={again} onChange={(e) => setAgain(e.target.value)} />
        </label>
        {message && (
          <p role={message.ok ? "status" : "alert"} className={`text-sm ${message.ok ? "text-success-text" : "text-danger"}`}>
            {message.text}
          </p>
        )}
        <Button type="submit" variant="primary">
          Change password
        </Button>
      </form>
      <Button variant="secondary" onClick={signOut}>
        Sign out
      </Button>
    </div>
  );
}
