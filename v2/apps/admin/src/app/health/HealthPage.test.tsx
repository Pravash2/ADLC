import { describe, it, expect, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import React from "react";
import HealthPage from "./page";

let health: unknown = {
  ok: false,
  checked_at: "2026-12-12T10:00:00Z",
  checks: [
    { name: "Runner", ok: false, detail: "The runner (adlc serve) is not running." },
    { name: "Docker", ok: true, detail: "Docker answers, so fixes can run in a sandbox" },
  ],
};

vi.mock("@/lib/api/hooks", () => ({
  useCurrentUser: () => ({ data: { name: "sam", role: "approver" }, isLoading: false }),
  useHealth: () => ({ data: health, isLoading: false, isError: health === null }),
  useSetupStatus: () => ({
    data: { jira_connected: true, llm_configured: true, langfuse_connected: false, github_connected: false, is_complete: true },
  }),
}));

describe("HealthPage", () => {
  it("shows each check and what is wrong", () => {
    render(<HealthPage />);
    expect(screen.getByText("Needs attention")).toBeInTheDocument();
    const checks = screen.getByRole("region", { name: "Health checks" });
    expect(within(checks).getByText("The runner (adlc serve) is not running.")).toBeInTheDocument();
    const integrations = screen.getByRole("region", { name: "Integrations" });
    expect(within(integrations).getByText(/Optional: not set up/)).toBeInTheDocument();
  });

  it("says how to start the API when it does not answer", () => {
    health = null;
    render(<HealthPage />);
    expect(screen.getByText("Could not reach the API")).toBeInTheDocument();
    expect(screen.getByText("uv run adlc api")).toBeInTheDocument();
  });
});
