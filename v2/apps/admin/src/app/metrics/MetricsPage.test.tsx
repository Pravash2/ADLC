import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import React from "react";
import MetricsPage from "./page";
import { mockMetrics, mockGoldenReport } from "@/mocks/db";
import type { MetricsResponse } from "@/lib/api/schemas";

let metrics: MetricsResponse = mockMetrics.sprint;
let golden = mockGoldenReport;

vi.mock("@/lib/api/hooks", () => ({
  useCurrentUser: () => ({ data: { name: "sam", role: "approver" }, isLoading: false }),
  useMetrics: () => ({ data: metrics, isLoading: false }),
  useGoldenEvals: () => ({ data: golden, isLoading: false }),
}));

describe("MetricsPage", () => {
  it("shows the real numbers", () => {
    metrics = mockMetrics.sprint;
    render(<MetricsPage />);
    expect(screen.getByText("Median ticket → fix ready")).toBeInTheDocument();
    expect(screen.getAllByText("34 min").length).toBeGreaterThan(0);
    expect(screen.getByText("82%")).toBeInTheDocument();
    expect(screen.getByText("$1.18")).toBeInTheDocument();
    expect(screen.getByText(metrics.per_story[0].external_key)).toBeInTheDocument();
  });

  it("says 'Not measured yet' instead of a made-up number", () => {
    metrics = {
      ...mockMetrics.sprint,
      ticket_to_pr_median_min: null,
      human_edit_rate: null,
      escaped_bugs_per_story: null,
      golden_eval_regressions: null,
    };
    render(<MetricsPage />);
    expect(screen.getAllByText("Not measured yet")).toHaveLength(4);
    expect(screen.queryByText("34 min")).toBeInTheDocument(); // a per-ticket time is still real
  });

  it("explains how to run evals when there are no cases, with no button that costs money", () => {
    golden = { ...mockGoldenReport, total_cases: 0, results: [] };
    render(<MetricsPage />);
    expect(screen.getByText("No cases yet")).toBeInTheDocument();
    expect(screen.getByText("uv run adlc eval")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /run/i })).not.toBeInTheDocument();
  });
});
