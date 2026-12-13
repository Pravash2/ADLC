import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import React from "react";
import AuditPage from "./page";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { mockEvents } from "@/mocks/db";

vi.mock("@/lib/api/hooks", () => ({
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
  useEvents: () => ({
    data: mockEvents,
    isLoading: false,
  }),
}));

function renderAuditPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <AuditPage />
    </QueryClientProvider>
  );
}

describe("AuditPage", () => {
  it("renders audit log header and CSV export link", () => {
    renderAuditPage();

    expect(screen.getByText("Audit Log & Security Trail")).toBeInTheDocument();
    expect(screen.getByText("Export CSV")).toBeInTheDocument();
    expect(screen.getByPlaceholderText(/search action, source, or payload/i)).toBeInTheDocument();
  });

  it("renders audit events table and allows inspecting JSON payload", () => {
    renderAuditPage();

    expect(screen.getByText(/Audit Records/i)).toBeInTheDocument();
    expect(screen.getByText("run.validation_loop")).toBeInTheDocument();
    expect(screen.getByText("spec.generated")).toBeInTheDocument();

    const inspectButtons = screen.getAllByRole("button", { name: /Inspect JSON/i });
    expect(inspectButtons.length).toBeGreaterThan(0);

    // Click inspect JSON
    fireEvent.click(inspectButtons[0]);

    expect(screen.getByText(/Event Payload & Metadata/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Hide JSON/i })).toBeInTheDocument();
  });
});
