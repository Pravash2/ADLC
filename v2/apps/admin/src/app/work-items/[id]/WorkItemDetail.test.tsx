import { describe, it, expect, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import React from "react";
import WorkItemDetailPage from "./page";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { mockWorkItems, mockRuns, mockArtifacts, mockApprovals } from "@/mocks/db";

// Mock next/navigation params
vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "d0100000-0000-0000-0000-000000000014" }),
  usePathname: () => "/work-items/d0100000-0000-0000-0000-000000000014",
}));

// Mock current user
vi.mock("@/lib/api/hooks", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/hooks")>();
  return {
    ...actual,
    useCurrentUser: () => ({
      data: {
        id: "u0100000-0000-0000-0000-000000000001",
        name: "Pravash",
        email: "pravash@pocketcounsel.ai",
        role: "approver",
      },
      isLoading: false,
      setRole: vi.fn(),
    }),
    useWorkItemDetail: () => ({
      data: {
        item: mockWorkItems[0], // SCRUM-14
        runs: mockRuns.filter((r) => r.work_item_id === mockWorkItems[0].id),
        artifacts: mockArtifacts.filter((a) => a.work_item_id === mockWorkItems[0].id),
        approvals: mockApprovals.filter((ap) => ap.work_item_id === mockWorkItems[0].id),
        events: [],
      },
      isLoading: false,
      error: null,
    }),
    useCreateApproval: () => ({
      mutateAsync: vi.fn(),
      isPending: false,
    }),
  };
});

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <WorkItemDetailPage />
    </QueryClientProvider>
  );
}

describe("WorkItemDetailPage (Stage 9b)", () => {
  it("renders ticket header, external key, Jira link and status badges", () => {
    renderPage();

    expect(screen.getByText("Back to Pipeline")).toBeInTheDocument();
    expect(screen.getByText("SCRUM-14")).toBeInTheDocument();
    expect(screen.getByText("Show only the sections the answer actually cites")).toBeInTheDocument();
    expect(screen.getByText(/Legal Precision/i)).toBeInTheDocument();
    expect(screen.getByText("pocketcounsel/ai-server")).toBeInTheDocument();
  });

  it("renders human gate approval panel for waiting_approval item", () => {
    renderPage();

    const gateRegion = screen.getByRole("region", { name: "Human gate approval" });
    expect(gateRegion).toBeInTheDocument();
    expect(within(gateRegion).getByText("Gate 1: review the analysis")).toBeInTheDocument();
  });

  it("renders cost budget card with spend and limit", () => {
    renderPage();

    expect(screen.getByText("Cost / Budget")).toBeInTheDocument();
    expect(screen.getByText("Within budget")).toBeInTheDocument();
    expect(screen.getAllByText("$0.42").length).toBeGreaterThan(0);
    expect(screen.getByText("$2.50")).toBeInTheDocument();
  });

  it("renders artifacts viewer with generated spec markdown", () => {
    renderPage();

    expect(screen.getByText("Artifacts & Deliverables")).toBeInTheDocument();
    expect(screen.getByText(/Show Only Cited Sections in Legal Citations Tray/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Copy Markdown/i })).toBeInTheDocument();
  });

  it("renders orchestrator run history with model and token count", () => {
    renderPage();

    expect(screen.getByText(/Agent Runs/i)).toBeInTheDocument();
    expect(screen.getByText("claude-3-5-sonnet-20241022")).toBeInTheDocument();
    expect(screen.getByText(/12,450 in · 2,840 out/i)).toBeInTheDocument();
  });
});
