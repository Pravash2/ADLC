import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import React from "react";
import { SetupStatusBanner } from "./SetupStatusBanner";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

let mockStatus = {
  jira_connected: true,
  github_connected: true,
  langfuse_connected: true,
  llm_configured: true,
  is_complete: true,
  config: {
    jira: {
      url: "https://pocketcounsel.atlassian.net",
      email: "pravash@pocketcounsel.ai",
      api_token: "test",
      project_key: "ADLC",
    },
    github: {
      repo_full_name: "pocketcounsel/ai-server",
      default_branch: "main",
      auth_method: "app",
      token_or_key: "key",
      app_id: "109842",
    },
    langfuse: {
      host: "https://cloud.langfuse.com",
      public_key: "pk-test",
      secret_key: "sk-test",
    },
    llm: {
      anthropic_api_key: "sk-ant-test",
      default_model: "claude-3-5-sonnet-20241022",
      cost_limit_usd: "5.00",
    },
  },
};

vi.mock("@/lib/api/hooks", () => ({
  useSetupStatus: () => ({
    data: mockStatus,
    isLoading: false,
  }),
}));

function renderBanner() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <SetupStatusBanner />
    </QueryClientProvider>
  );
}

describe("SetupStatusBanner Component", () => {
  it("renders active integrations summary when setup is complete", () => {
    mockStatus.is_complete = true;
    mockStatus.langfuse_connected = false;
    mockStatus.github_connected = false;
    renderBanner();

    expect(screen.getByText(/Integrations:/i)).toBeInTheDocument();
    expect(screen.getByText("Jira")).toBeInTheDocument();
    expect(screen.getByText("Local patches")).toBeInTheDocument(); // no GitHub token
    expect(screen.getByText(/\(not set up\)/)).toBeInTheDocument(); // Langfuse is not claimed
    expect(screen.getByText(/Manage in Settings/i)).toBeInTheDocument();

    const link = screen.getByRole("link", { name: /Manage in Settings/i });
    expect(link).toHaveAttribute("href", "/settings");
  });

  it("renders alert banner when setup is incomplete", () => {
    mockStatus.is_complete = false;
    (mockStatus as { missing?: string[] }).missing = ["a model API key"];
    renderBanner();

    expect(screen.getByText("Pipeline setup incomplete")).toBeInTheDocument();
    // it names only what this setup is missing, not every optional integration
    expect(screen.getByText(/Still needed: a model API key/i)).toBeInTheDocument();
    expect(screen.queryByText(/Langfuse/i)).not.toBeInTheDocument();

    const launchLink = screen.getByRole("link", { name: /Open Settings →/i });
    expect(launchLink).toHaveAttribute("href", "/settings");
  });
});
