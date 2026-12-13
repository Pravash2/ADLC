import type { RequestHandler } from "msw";

/**
 * NEXT_PUBLIC_API_MODE
 *   mock   (default)  every endpoint is answered by the in-browser mock server
 *   hybrid            the DASHBOARD endpoints go to the real backend; everything else stays mocked
 *   live              nothing is mocked
 */
export type ApiMode = "mock" | "hybrid" | "live";

/** Endpoints served by the real backend in hybrid mode: the board, the work item page, approvals. */
export const LIVE_PATHS = ["/work-items", "/approvals"];

export function apiMode(raw: string | undefined = process.env.NEXT_PUBLIC_API_MODE): ApiMode {
  return raw === "hybrid" || raw === "live" ? raw : "mock";
}

/** Whether the browser mock server should run at all. */
export function mocksEnabled(mode: ApiMode): boolean {
  return mode !== "live";
}

/** The mock handlers to start with: in hybrid mode the dashboard's endpoints are left out. */
export function selectHandlers(all: RequestHandler[], mode: ApiMode): RequestHandler[] {
  if (mode !== "hybrid") return all;
  return all.filter((handler) => {
    const path = String((handler.info as { path?: unknown }).path ?? "");
    return !LIVE_PATHS.some((live) => path.includes(live));
  });
}
