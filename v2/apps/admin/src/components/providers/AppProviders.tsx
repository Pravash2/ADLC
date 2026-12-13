"use client";

import React, { useState, useEffect } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ProjectProvider } from "@/lib/project";
import { AuthGate } from "./AuthGate";

export function AppProviders({ children }: { children: React.ReactNode }) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 5000,
            retry: 1,
            refetchOnWindowFocus: false,
          },
        },
      })
  );

  const [isReady, setIsReady] = useState(false);

  useEffect(() => {
    // "mock" and "hybrid" both start the browser mock server (hybrid mocks only part of the API)
    const isMock = process.env.NEXT_PUBLIC_API_MODE !== "live";

    let timeoutId: ReturnType<typeof setTimeout> | undefined;

    if (isMock && typeof window !== "undefined") {
      // Safety fallback: ensure UI renders even if ServiceWorker registration stalls
      timeoutId = setTimeout(() => {
        setIsReady(true);
      }, 1500);

      import("@/mocks/browser")
        .then(async ({ worker }) => {
          if (worker) {
            await worker.start({
              onUnhandledRequest: "bypass",
              serviceWorker: {
                url: "/mockServiceWorker.js",
              },
            });
          }
          if (timeoutId) clearTimeout(timeoutId);
          setIsReady(true);
        })
        .catch((err) => {
          console.error("Failed to start MSW worker", err);
          if (timeoutId) clearTimeout(timeoutId);
          setIsReady(true);
        });
    } else {
      setIsReady(true);
    }

    return () => {
      if (timeoutId) clearTimeout(timeoutId);
    };
  }, []);

  return (
    <QueryClientProvider client={queryClient}>
      {isReady ? (
        <ProjectProvider>
          <AuthGate>{children}</AuthGate>
        </ProjectProvider>
      ) : (
        <div className="min-h-screen flex items-center justify-center bg-background text-muted text-sm">
          Loading ADLC Admin...
        </div>
      )}
    </QueryClientProvider>
  );
}

