"use client";

import React, { useEffect } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useAuthStatus } from "@/lib/api/hooks";

// With ADLC_LOGIN=password: signed out goes to /login, a temporary password to /account.
// With login off, everyone is signed in and this does nothing.
export function AuthGate({ children }: { children: React.ReactNode }) {
  const { data: status, isLoading } = useAuthStatus();
  const pathname = usePathname();
  const router = useRouter();

  const target =
    !status || status.mode === "off"
      ? null
      : !status.signed_in
        ? pathname === "/login" ? null : "/login"
        : status.must_change && pathname !== "/account"
          ? "/account"
          : null;

  useEffect(() => {
    if (target) router.replace(target);
  }, [target, router]);

  if (isLoading || target) {
    return <div className="flex-1 flex items-center justify-center text-muted text-sm">Loading…</div>;
  }
  return <>{children}</>;
}
