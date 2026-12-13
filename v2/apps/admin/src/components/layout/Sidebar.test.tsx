import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import React from "react";
import { Sidebar } from "./Sidebar";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

// Mock next/navigation
vi.mock("next/navigation", () => ({
  usePathname: () => "/",
}));

// Mock current user hook
vi.mock("@/lib/api/hooks", () => ({
  useCurrentUser: () => ({
    data: {
      id: "test-user-id",
      name: "Pravash",
      email: "pravash@pocketcounsel.ai",
      role: "approver",
    },
    isLoading: false,
    setRole: vi.fn(),
  }),
  useAuthStatus: () => ({ data: { mode: "password", signed_in: true } }),
  useProjects: () => ({
    data: [{ name: "mobile-app", repo: "me/mobile", ships_as: null, setup_problem: null, tickets: 1, waiting_for_you: 0, running: 0, done: 1, spent_usd: "0.06" }],
  }),
}));

describe("Sidebar component", () => {
  it("renders ADLC brand, navigation links and user profile", () => {
    const queryClient = new QueryClient();
    render(
      <QueryClientProvider client={queryClient}>
        <Sidebar />
      </QueryClientProvider>
    );

    expect(screen.getByText("ADLC")).toBeInTheDocument();
    expect(screen.getByText("Agentic Dev Cycle")).toBeInTheDocument();
    const picker = screen.getByLabelText("Project");
    expect(picker).toHaveValue(""); // All projects until you pick one
    expect(screen.getByRole("option", { name: "mobile-app" })).toBeInTheDocument();
    expect(screen.getByText("Projects")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Your account" })).toHaveAttribute("href", "/account");
    expect(screen.getByRole("button", { name: "Sign out" })).toBeInTheDocument();
    expect(screen.getByText("Pipeline")).toBeInTheDocument();
    expect(screen.getByText("Agents")).toBeInTheDocument();
    expect(screen.getByText("Metrics")).toBeInTheDocument();
    expect(screen.getByText("Audit log")).toBeInTheDocument();
    expect(screen.getByText("Pravash")).toBeInTheDocument();
    expect(screen.getByText("approver")).toBeInTheDocument();
  });
});


describe("Sidebar project switcher", () => {
  it("remembers the project you pick", async () => {
    window.localStorage.clear();
    const { ProjectProvider } = await import("@/lib/project");
    const { fireEvent } = await import("@testing-library/react");
    render(
      <QueryClientProvider client={new QueryClient()}>
        <ProjectProvider>
          <Sidebar />
        </ProjectProvider>
      </QueryClientProvider>
    );
    fireEvent.change(screen.getByLabelText("Project"), { target: { value: "mobile-app" } });
    expect(screen.getByLabelText("Project")).toHaveValue("mobile-app");
    expect(screen.getByText("me/mobile")).toBeInTheDocument();
    expect(window.localStorage.getItem("adlc-project")).toBe("mobile-app");
  });
});
