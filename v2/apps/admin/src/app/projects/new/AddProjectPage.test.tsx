import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import AddProjectPage from "./page";
import { ProjectProvider } from "@/lib/project";

const push = vi.fn();
const checkProject = vi.fn();
const addProject = vi.fn();
const scanRepo = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.mock("@/lib/api/client", () => ({
  apiClient: {
    checkProject: (...a: unknown[]) => checkProject(...a),
    addProject: (...a: unknown[]) => addProject(...a),
    scanRepo: (...a: unknown[]) => scanRepo(...a),
  },
}));
vi.mock("@/components/layout/Header", () => ({ Header: ({ title }: { title: string }) => <h1>{title}</h1> }));

const wrap = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ProjectProvider>
        <AddProjectPage />
      </ProjectProvider>
    </QueryClientProvider>
  );

function fill() {
  const set = (label: string, value: string) => fireEvent.change(screen.getByLabelText(new RegExp(`^${label}`)), { target: { value } });
  set("Name", "billing-api");
  set("GitHub repo", "acme/billing-api");
  set("Local clone", "~/work/billing-api");
  set("Project name there", "billing");
  set("Approvers", "Ada, ada@example.com");
}

describe("AddProjectPage", () => {
  it("shows the problems the check finds, and keeps Add off", async () => {
    checkProject.mockResolvedValue({ diff: [], problems: ["repo_path: there is no folder at ~/work/billing-api"] });
    wrap();
    fill();
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("no folder");
    expect(screen.getByRole("button", { name: "Add project" })).toBeDisabled();
  });

  it("adds the project once the check passes", async () => {
    checkProject.mockResolvedValue({ diff: [{ path: ["services", "billing-api"], old: null, new: {} }], problems: [] });
    addProject.mockResolvedValue({ name: "billing-api", restart: true });
    wrap();
    fill();
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    await screen.findByRole("status");
    expect(checkProject.mock.calls[0][0].approvers).toEqual(["Ada", "ada@example.com"]);
    fireEvent.click(screen.getByRole("button", { name: "Add project" }));
    await vi.waitFor(() => expect(push).toHaveBeenCalledWith("/projects"));
  });

  it("scans the repo: fills the branch and saves only the skills left ticked", async () => {
    scanRepo.mockResolvedValue({
      target_branch: "ota/1.0.6",
      branch_reason: "CI publishes an over-the-air update from ota/X.Y.Z",
      skills: [
        { name: "ota-safe-changes", applies_to: ["**"], detected_from: [".github/workflows/ota.yml"], body: "# Skill: OTA" },
        { name: "i18n", applies_to: ["**/*.tsx"], detected_from: ["src/i18n/locales/"], body: "# Skill: i18n" },
      ],
    });
    checkProject.mockResolvedValue({ diff: [], problems: [] });
    addProject.mockResolvedValue({ name: "billing-api", restart: true, skills: ["ota-safe-changes.md"] });
    wrap();
    fill();
    fireEvent.click(screen.getByRole("button", { name: "Scan repo" }));
    await screen.findByText("Skills the fix agent will follow");
    expect(scanRepo).toHaveBeenCalledWith("~/work/billing-api");
    expect(screen.getByLabelText(/^Target branch/)).toHaveValue("ota/1.0.6");
    fireEvent.click(screen.getByLabelText("Keep i18n"));
    fireEvent.click(screen.getByRole("button", { name: "Check" }));
    await screen.findByRole("status");
    fireEvent.click(screen.getByRole("button", { name: "Add project" }));
    await vi.waitFor(() => expect(addProject).toHaveBeenCalled());
    const sent = addProject.mock.lastCall?.[0];
    expect(sent.target_branch).toBe("ota/1.0.6");
    expect(sent.skills).toEqual(["ota-safe-changes"]);
  });
});
