import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent, within } from "@testing-library/react";
import React from "react";
import ProjectsPage from "./page";
import { ProjectProvider } from "@/lib/project";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.mock("@/lib/api/hooks", () => ({
  useCurrentUser: () => ({ data: { name: "sam", role: "approver" }, isLoading: false }),
  useProjects: () => ({
    isLoading: false,
    error: null,
    data: [
      { name: "mobile-app", repo: "me/mobile", ships_as: "OTA update to Staging (ota/1.0.6)", setup_problem: null, tickets: 2, waiting_for_you: 1, running: 0, done: 1, spent_usd: "0.06" },
      { name: "trinet-assistant", repo: "your-org/trinet-assistant", ships_as: "Merge into main", setup_problem: "The repo in adlc.yaml is still a placeholder", tickets: 0, waiting_for_you: 0, running: 0, done: 0, spent_usd: "0.00" },
    ],
  }),
}));

describe("ProjectsPage", () => {
  it("shows a card per project, with what waits for you and what is not set up", () => {
    render(<ProjectProvider><ProjectsPage /></ProjectProvider>);
    const mobile = screen.getByRole("button", { name: "Open mobile-app" });
    expect(within(mobile).getByText("Ready")).toBeInTheDocument();
    expect(within(mobile).getByText(/OTA update to Staging/)).toBeInTheDocument();
    const trinet = screen.getByRole("button", { name: "Open trinet-assistant" });
    expect(within(trinet).getByText("Not set up")).toBeInTheDocument();
    expect(within(trinet).getByText(/still a placeholder/)).toBeInTheDocument();
  });

  it("opens a project: remembers it and goes to its board", () => {
    window.localStorage.clear();
    render(<ProjectProvider><ProjectsPage /></ProjectProvider>);
    fireEvent.click(screen.getByRole("button", { name: "Open mobile-app" }));
    expect(window.localStorage.getItem("adlc-project")).toBe("mobile-app");
    expect(push).toHaveBeenCalledWith("/");
  });
});
