import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, within, waitFor } from "@testing-library/react";
import React from "react";
import SettingsPage from "./page";
import { ProjectProvider } from "@/lib/project";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { changesFrom } from "@/lib/settings";

const settings = {
  global: { mode: "full" as const, run_usd: "2.05", day_usd: "25.00", approvers: [], gate_timeout_days: 14 },
  services: {
    "mobile-app": {
      repo: "me/mobile",
      target_branch: "ota/1.0.6",
      test_command: ["jest", "--ci"],
      lint_command: ["eslint", "."],
      typecheck_command: ["tsc", "--noEmit"],
      blocked_paths: ["ios/*"],
      approvers: [],
      accept_reports: true,
    },
  },
  keys: [
    { name: "Jira", set: true },
    { name: "GitHub token", set: false },
  ],
  file: "/x/config/adlc.yaml",
};

const check = vi.fn();
const save = vi.fn();
const test = vi.fn();

vi.mock("@/lib/api/hooks", () => ({
  useCurrentUser: () => ({ data: { name: "sam", role: "approver" }, isLoading: false }),
  useSettings: () => ({ data: settings, isLoading: false, error: null }),
  useSettingsHistory: () => ({ data: [{ by: "sam", at: "2026-12-12T10:00:00Z", diff: [{ path: ["caps", "day_usd"], old: "20.00", new: "25.00" }] }] }),
  useCheckSettings: () => ({ mutateAsync: check, isPending: false }),
  useSaveSettings: () => ({ mutateAsync: save, isPending: false }),
  useTestConnection: () => ({ mutateAsync: test }),
  useAuthStatus: () => ({ data: { mode: "off", signed_in: true } }),
  usePeople: () => ({ data: [], error: null }),
}));

describe("SettingsPage", () => {
  beforeEach(() => {
    check.mockReset();
    save.mockReset();
    test.mockReset();
    window.localStorage.clear();
  });

  it("shows keys only as set or not set", () => {
    render(<QueryClientProvider client={new QueryClient()}><ProjectProvider><SettingsPage /></ProjectProvider></QueryClientProvider>);
    const keys = screen.getByRole("region", { name: "Keys" });
    expect(within(keys).getByText("Set")).toBeInTheDocument();
    expect(within(keys).getByText("Not set")).toBeInTheDocument();
  });

  it("reviews a change before it can be saved, then saves it", async () => {
    check.mockResolvedValue({ diff: [{ path: ["caps", "day_usd"], old: "25.00", new: "30.00" }], problems: [] });
    save.mockResolvedValue({ diff: [], restart: true });
    render(<QueryClientProvider client={new QueryClient()}><ProjectProvider><SettingsPage /></ProjectProvider></QueryClientProvider>);
    expect(screen.queryByRole("button", { name: "Save" })).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/Budget per day/), { target: { value: "30.00" } });
    expect(screen.getByText("1 change not saved")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Review changes" }));
    await waitFor(() => expect(check).toHaveBeenCalledWith([{ path: ["caps", "day_usd"], value: "30.00" }]));
    expect(await screen.findByText("caps.day_usd")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(save).toHaveBeenCalled());
    expect(await screen.findByText(/Restart/)).toBeInTheDocument();
  });

  it("shows why a change cannot be saved", async () => {
    check.mockResolvedValue({ diff: [], problems: ["caps.run_usd must be an amount like 2.05"] });
    render(<QueryClientProvider client={new QueryClient()}><ProjectProvider><SettingsPage /></ProjectProvider></QueryClientProvider>);
    fireEvent.change(screen.getByLabelText(/Budget per ticket/), { target: { value: "lots" } });
    fireEvent.click(screen.getByRole("button", { name: "Review changes" }));
    expect(await screen.findByText("caps.run_usd must be an amount like 2.05")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save" })).not.toBeInTheDocument();
  });

  it("with All projects, shows the shared settings and asks you to pick a project", () => {
    render(<QueryClientProvider client={new QueryClient()}><ProjectProvider><SettingsPage /></ProjectProvider></QueryClientProvider>);
    expect(screen.getByText("Settings: all projects")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "General" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Project mobile-app" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "mobile-app" }));
    expect(screen.getByRole("region", { name: "Project mobile-app" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "General" })).not.toBeInTheDocument();
  });

  it("tests a project's repo and shows the answer", async () => {
    window.localStorage.setItem("adlc-project", "mobile-app");
    test.mockResolvedValue({ ok: true, message: "Clone found, and it has ota/1.0.6" });
    render(<QueryClientProvider client={new QueryClient()}><ProjectProvider><SettingsPage /></ProjectProvider></QueryClientProvider>);
    fireEvent.click(screen.getByRole("button", { name: "Test repo" }));
    expect(await screen.findByText("Clone found, and it has ota/1.0.6")).toBeInTheDocument();
    expect(test).toHaveBeenCalledWith({ what: "repo", service: "mobile-app" });
  });
});

describe("changesFrom", () => {
  it("turns a command typed with spaces into a list change, and skips what did not change", () => {
    const draft = {
      ...settings,
      services: { "mobile-app": { ...settings.services["mobile-app"], test_command: ["jest"] } },
    };
    expect(changesFrom(settings, draft)).toEqual([
      { path: ["services", "mobile-app", "test_command"], value: ["jest"] },
    ]);
  });
});
