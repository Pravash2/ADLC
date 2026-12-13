import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import React from "react";
import { ApprovalPanel } from "./ApprovalPanel";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { mockWorkItems, mockRuns, mockArtifacts } from "@/mocks/db";

// Mutable user role for testing role gating
let testRole = "approver";
const mutateAsyncMock = vi.fn();

vi.mock("@/lib/api/hooks", () => ({
  useCurrentUser: () => ({
    data: {
      id: "u0100000-0000-0000-0000-000000000001",
      name: "Pravash",
      email: "pravash@pocketcounsel.ai",
      role: testRole,
    },
    isLoading: false,
    setRole: (r: string) => {
      testRole = r;
    },
  }),
  useCreateApproval: () => ({
    mutateAsync: mutateAsyncMock,
    isPending: false,
  }),
}));

function renderPanel(item = mockWorkItems[0], runs = mockRuns, artifacts = mockArtifacts) {
  const queryClient = new QueryClient();
  return render(
    <QueryClientProvider client={queryClient}>
      <ApprovalPanel item={item} runs={runs} artifacts={artifacts} />
    </QueryClientProvider>
  );
}

describe("ApprovalPanel Component (Stage 9b)", () => {
  beforeEach(() => {
    testRole = "approver";
    mutateAsyncMock.mockReset();
    mutateAsyncMock.mockResolvedValue({ id: "mock-approval-id" });
  });

  it("renders nothing when item is not in waiting_approval status", () => {
    const doneItem = { ...mockWorkItems[0], status: "done" as const };
    const { container } = renderPanel(doneItem);
    expect(container.firstChild).toBeNull();
  });

  it("renders Spec Review Gate for plan stage when waiting approval", () => {
    const waitingItem = {
      ...mockWorkItems[0],
      stage: "plan" as const,
      status: "waiting_approval" as const,
    };
    renderPanel(waitingItem);

    expect(screen.getByText("Gate 1: review the analysis")).toBeInTheDocument();
    expect(screen.getByText("Action Required")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve analysis" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ask for a second look" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reject" })).toBeInTheDocument();
  });

  it("disables approval buttons and shows warning for viewer role", () => {
    testRole = "viewer";
    const waitingItem = {
      ...mockWorkItems[0],
      stage: "plan" as const,
      status: "waiting_approval" as const,
    };
    renderPanel(waitingItem);

    expect(screen.getByText(/You are signed in as a/i)).toBeInTheDocument();
    expect(screen.getAllByText(/Viewer/i).length).toBeGreaterThan(0);

    const approveBtn = screen.getByRole("button", { name: "Approve analysis" });
    expect(approveBtn).toBeDisabled();
  });

  it("validates required feedback comment when requesting changes", async () => {
    const waitingItem = {
      ...mockWorkItems[0],
      stage: "plan" as const,
      status: "waiting_approval" as const,
    };
    renderPanel(waitingItem);

    // Click "Ask for a second look"
    const reqChangesBtn = screen.getByRole("button", { name: "Ask for a second look" });
    fireEvent.click(reqChangesBtn);

    // Comment box opens
    const submitBtn = screen.getByRole("button", { name: /Confirm & Submit/i });
    fireEvent.click(submitBtn);

    // Error message appears
    expect(
      screen.getByText("A feedback comment is required when requesting changes or rejecting.")
    ).toBeInTheDocument();
    expect(mutateAsyncMock).not.toHaveBeenCalled();
  });

  it("submits approval successfully with optional comment", async () => {
    const waitingItem = {
      ...mockWorkItems[0],
      stage: "plan" as const,
      status: "waiting_approval" as const,
    };
    renderPanel(waitingItem);

    // Click Approve
    const approveBtn = screen.getByRole("button", { name: "Approve analysis" });
    fireEvent.click(approveBtn);

    // Submit
    const submitBtn = screen.getByRole("button", { name: /Confirm & Submit/i });
    fireEvent.click(submitBtn);

    await waitFor(() => {
      expect(mutateAsyncMock).toHaveBeenCalledWith(
        expect.objectContaining({
          gate: "spec",
          decision: "approved",
          run_id: mockRuns[0].id,
        })
      );
    });
  });
});

describe("ApprovalPanel help", () => {
  it("explains a button and its cost when you press its ?", async () => {
    const { HelpTip } = await import("@/components/common/HelpTip");
    render(<HelpTip topic="reject" label="Reject" />);
    fireEvent.click(screen.getByRole("button", { name: "What does Reject do?" }));
    expect(screen.getByRole("note")).toHaveTextContent(/Stops work on this ticket/);
    expect(screen.getByRole("note")).toHaveTextContent(/Cost: Adds a comment in Jira/);
  });
});

describe("ApprovalPanel at the merge gate", () => {
  it("offers only 'I merged it' and Reject: a draft fix cannot get a second look", () => {
    testRole = "approver";
    renderPanel({ ...mockWorkItems[0], stage: "test", status: "waiting_approval" });
    expect(screen.getByRole("button", { name: "I merged it" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Ask for a second look" })).not.toBeInTheDocument();
  });
});
