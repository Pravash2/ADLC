import { describe, it, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { WorkItemHeader } from "./WorkItemHeader";
import { mockWorkItems } from "@/mocks/db";
import type { WorkItem } from "@/lib/api/schemas";

function renderHeader(item: WorkItem) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <WorkItemHeader item={item} />
    </QueryClientProvider>
  );
}

describe("WorkItemHeader trace link", () => {
  it("links to the ticket's trace when Langfuse is set up", () => {
    const url = "http://localhost:3100/project/adlc/traces/abc123";
    renderHeader({ ...mockWorkItems[0], trace_url: url });
    const link = screen.getByRole("link", { name: /open trace in langfuse/i });
    expect(link).toHaveAttribute("href", url);
    expect(link).toHaveAttribute("target", "_blank");
  });

  it("shows no trace link without Langfuse", () => {
    renderHeader({ ...mockWorkItems[0], trace_url: null });
    expect(screen.queryByRole("link", { name: /open trace in langfuse/i })).not.toBeInTheDocument();
  });

  it("hides Start Run on a finished ticket", () => {
    renderHeader({ ...mockWorkItems[0], status: "done" });
    expect(screen.queryByRole("button", { name: /Start Run/ })).not.toBeInTheDocument();
  });
});
