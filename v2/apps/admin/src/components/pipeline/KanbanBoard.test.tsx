import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import React from "react";
import { KanbanBoard } from "./KanbanBoard";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { mockWorkItems, mockMetrics } from "@/mocks/db";

function renderWithClient(ui: React.ReactElement) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
    },
  });
  return render(<QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>);
}

describe("KanbanBoard Component", () => {
  it("renders 4 stat tiles with waiting gates and median time", () => {
    renderWithClient(
      <KanbanBoard initialItems={mockWorkItems} metrics={mockMetrics.sprint} />
    );

    expect(screen.getByText("Waiting for you")).toBeInTheDocument();
    expect(screen.getByText("Agents running")).toBeInTheDocument();
    expect(screen.getByText("Spent vs cap")).toBeInTheDocument();
    expect(screen.getByText("Median ticket → fix ready")).toBeInTheDocument();
    expect(screen.getByText("Golden evals")).toBeInTheDocument();
    expect(screen.getByText("34 min")).toBeInTheDocument();
  });

  it("says 'not measured yet' instead of inventing a time or an eval count", () => {
    const empty = {
      ...mockMetrics.sprint,
      ticket_to_pr_median_min: null,
      golden_eval_regressions: null,
    };
    renderWithClient(<KanbanBoard initialItems={mockWorkItems} metrics={empty} />);
    expect(screen.getByText("Not measured yet")).toBeInTheDocument();
    expect(screen.getByText("No cases yet")).toBeInTheDocument();
    expect(screen.queryByText("34 min")).not.toBeInTheDocument();
  });

  it("renders all 7 columns including human gate markers", () => {
    renderWithClient(
      <KanbanBoard initialItems={mockWorkItems} metrics={mockMetrics.sprint} />
    );

    const board = screen.getByRole("region", { name: "Pipeline Kanban Board" });
    const b = within(board);

    expect(b.getByText("Ready")).toBeInTheDocument();
    expect(b.getByText("Analysing")).toBeInTheDocument();
    expect(b.getByText("Review analysis")).toBeInTheDocument();
    expect(b.getByText("Fixing")).toBeInTheDocument();
    expect(b.getByText("Checking")).toBeInTheDocument();
    expect(b.getByText("Review fix")).toBeInTheDocument();
    expect(b.getByText("Done")).toBeInTheDocument();

    // Check gate badges within board
    const gateBadges = b.getAllByText("Gate");
    expect(gateBadges.length).toBe(2);
  });

  it("filters items when typing in search input", async () => {
    renderWithClient(
      <KanbanBoard initialItems={mockWorkItems} metrics={mockMetrics.sprint} />
    );

    expect(screen.getByText("SCRUM-14")).toBeInTheDocument();
    expect(screen.getByText("SCRUM-38")).toBeInTheDocument();

    const searchInput = screen.getByPlaceholderText(/search key or title/i);
    fireEvent.change(searchInput, { target: { value: "Hindi translate" } });

    expect(screen.getByText("SCRUM-41")).toBeInTheDocument();
    expect(screen.queryByText("SCRUM-38")).not.toBeInTheDocument();
  });

  it("filters items by epic", () => {
    renderWithClient(
      <KanbanBoard initialItems={mockWorkItems} metrics={mockMetrics.sprint} />
    );

    const select = screen.getByLabelText(/epic:/i);
    fireEvent.change(select, { target: { value: "BNSS Migration" } });

    expect(screen.getByText("SCRUM-37")).toBeInTheDocument();
    expect(screen.queryByText("SCRUM-38")).not.toBeInTheDocument();
  });

  it("clicking Sync Jira triggers mutation and displays confirmation toast", async () => {
    renderWithClient(
      <KanbanBoard initialItems={mockWorkItems} metrics={mockMetrics.sprint} />
    );

    const syncButton = screen.getByRole("button", { name: "Sync Jira" });
    fireEvent.click(syncButton);

    await waitFor(() => {
      expect(screen.getByText(/synced with jira/i)).toBeInTheDocument();
    });
  });
});

describe("KanbanBoard empty states", () => {
  it("tells you how to get the first ticket in, instead of 'No items'", () => {
    renderWithClient(<KanbanBoard initialItems={[]} metrics={mockMetrics.sprint} />);
    const ready = screen.getByRole("group", { name: "Ready" });
    expect(within(ready).getByText(/then press Sync Jira/)).toBeInTheDocument();
    expect(screen.getByText("Nothing waiting for you")).toBeInTheDocument();
    expect(screen.queryByText("No items")).not.toBeInTheDocument();
  });
});
