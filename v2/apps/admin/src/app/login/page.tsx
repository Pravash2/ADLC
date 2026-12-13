"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { apiClient } from "@/lib/api/client";
import { Button } from "@/components/common/Button";

export default function LoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const router = useRouter();
  const queryClient = useQueryClient();

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const result = await apiClient.login(email, password);
      await queryClient.invalidateQueries();
      router.replace(result.must_change ? "/account" : "/");
    } catch (err) {
      setError((err as { detail?: string }).detail ?? (err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const field =
    "min-h-[42px] px-3 border border-border rounded-control bg-background text-body text-sm focus-visible:outline-2 focus-visible:outline-accent";

  return (
    <div className="flex-1 flex items-center justify-center py-16">
      <form onSubmit={submit} className="w-full max-w-sm bg-surface border border-border rounded-card p-6 flex flex-col gap-4">
        <div>
          <h1 className="font-heading font-semibold text-xl text-body">Sign in to ADLC</h1>
          <p className="text-xs text-muted">Ask an admin for an account.</p>
        </div>
        <label className="flex flex-col gap-1 text-xs font-medium text-body">
          Email
          <input className={field} type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1 text-xs font-medium text-body">
          Password
          <input className={field} type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        {error && (
          <p role="alert" className="text-sm text-danger">
            {error}
          </p>
        )}
        <Button type="submit" variant="primary" disabled={busy}>
          {busy ? "Signing in…" : "Sign in"}
        </Button>
      </form>
    </div>
  );
}
