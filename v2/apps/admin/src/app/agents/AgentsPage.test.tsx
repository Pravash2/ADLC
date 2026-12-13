import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import React from "react";
import AgentsPage from "./page";
import { ProjectProvider } from "@/lib/project";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { mockAgents } from "@/mocks/db";

const overview = {
  services: ["mobile-app", "other-app"],
  service: "mobile-app",
  plan: [
    { n: "1", name: "Pick up the ticket", detail: "SCRUM tickets", tag: "Jira" },
    { n: "2", name: "Gate 1: approve the analysis", detail: "A person decides", tag: "Gate" },
  ],
  connections: [
    { name: "Jira (mcp)", used_for: "Tickets and labels", access: "Read + write", status: "Configured" },
    { name: "Openai", used_for: "Model calls (paid)", access: "Calls only", status: "Not set up" },
  ],
  skills: [
    { file: "offline-errors.md", body: "# Offline errors\nNever show the URL", updated: "2026-12-12" },
    { file: "styles.md", body: "# Styles\nUse theme colours", updated: "2026-12-11" },
  ],
};
const asked: (string | undefined)[] = [];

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
  useAgents: () => ({ data: mockAgents, isLoading: false }),
  useSkillsAndTools: (service?: string) => {
    asked.push(service);
    const empty = service === "other-app";
    return {
      data: empty
        ? { ...overview, service: "other-app", plan: [], connections: [], skills: [] }
        : overview,
      isLoading: false,
      error: null,
    };
  },
}));

function renderAgentsPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <ProjectProvider><AgentsPage /></ProjectProvider>
    </QueryClientProvider>
  );
}

describe("AgentsPage (Skills & Tools)", () => {
  it("shows the plan the server sent", () => {
    renderAgentsPage();
    expect(screen.getByText("Skills and Tools")).toBeInTheDocument();
    expect(screen.getByText("Pick up the ticket")).toBeInTheDocument();
    expect(screen.getByText("Gate 1: approve the analysis")).toBeInTheDocument();
    expect(screen.queryByText("Rank hypotheses")).not.toBeInTheDocument(); // the old fake plan
  });

  it("shows the tools the server sent, with an honest status", () => {
    renderAgentsPage();
    expect(screen.getByText("Jira (mcp)")).toBeInTheDocument();
    expect(screen.getByText("Configured")).toBeInTheDocument();
    expect(screen.getByText("Not set up")).toBeInTheDocument();
    expect(screen.queryByText("Qdrant (staging)")).not.toBeInTheDocument();
  });

  it("lists the skill files and shows the one you pick", () => {
    renderAgentsPage();
    expect(screen.getAllByText("offline-errors.md").length).toBeGreaterThan(0);
    expect(screen.getByText(/Never show the URL/)).toBeInTheDocument();
    fireEvent.click(screen.getAllByText("styles.md")[0]);
    expect(screen.getByText(/Use theme colours/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Copy Skill/i })).toBeInTheDocument();
  });

  it("asks for another service when you pick it, and says when it has no skills", () => {
    renderAgentsPage();
    fireEvent.change(screen.getByLabelText("Service:"), { target: { value: "other-app" } });
    expect(asked).toContain("other-app");
    expect(screen.getByText(/No skill files yet for this service/)).toBeInTheDocument();
  });

  it("still lists the configured agents", () => {
    renderAgentsPage();
    expect(screen.getByText(/Configured Agents/)).toBeInTheDocument();
  });
});
