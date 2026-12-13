import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "./client";
import {
  StartRunPayload,
  CreateApprovalPayload,
  CreateAgentPayload,
  Role,
  JiraConfig,
  GithubConfig,
  LangfuseConfig,
  LlmConfig,
  SetupConfig,
} from "./schemas";
import { useState, useEffect } from "react";

// Local storage key for testing different roles in mock mode
const MOCK_ROLE_KEY = "adlc_mock_role";

export function useCurrentUser() {
  const [overrideRole, setOverrideRole] = useState<Role | null>(null);

  useEffect(() => {
    if (typeof window !== "undefined") {
      const stored = localStorage.getItem(MOCK_ROLE_KEY) as Role | null;
      if (stored) setOverrideRole(stored);
    }
  }, []);

  const query = useQuery({
    queryKey: ["me"],
    queryFn: apiClient.getCurrentUser,
  });

  const setRole = (newRole: Role) => {
    localStorage.setItem(MOCK_ROLE_KEY, newRole);
    setOverrideRole(newRole);
  };

  const user = query.data
    ? {
        ...query.data,
        role: overrideRole || query.data.role,
      }
    : undefined;

  return {
    ...query,
    data: user,
    setRole,
  };
}

export function useWorkItems(params?: { stage?: string; status?: string; epic?: string; q?: string; service?: string }) {
  return useQuery({
    queryKey: ["work-items", params],
    queryFn: () => apiClient.getWorkItems(params),
  });
}

export function useWorkItemDetail(id: string) {
  return useQuery({
    queryKey: ["work-item", id],
    queryFn: () => apiClient.getWorkItemDetail(id),
    enabled: Boolean(id),
  });
}

export function useStartRun() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: StartRunPayload }) =>
      apiClient.startRun(id, payload),
    onSuccess: (_, variables) => {
      queryClient.invalidateQueries({ queryKey: ["work-item", variables.id] });
      queryClient.invalidateQueries({ queryKey: ["work-items"] });
    },
  });
}

export function useCreateApproval() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: CreateApprovalPayload) => apiClient.createApproval(payload),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ["work-item", data.work_item_id] });
      queryClient.invalidateQueries({ queryKey: ["work-items"] });
      queryClient.invalidateQueries({ queryKey: ["metrics"] });
      queryClient.invalidateQueries({ queryKey: ["events"] });
    },
  });
}

export function useSyncJira() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: apiClient.syncJira,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["work-items"] });
    },
  });
}

export function useSkillsAndTools(service?: string) {
  return useQuery({
    queryKey: ["skills-and-tools", service],
    queryFn: () => apiClient.getSkillsAndTools(service),
  });
}

export function useAgents() {
  return useQuery({
    queryKey: ["agents"],
    queryFn: apiClient.getAgents,
  });
}

export function useAgentVersions(name: string) {
  return useQuery({
    queryKey: ["agent-versions", name],
    queryFn: () => apiClient.getAgentVersions(name),
    enabled: Boolean(name),
  });
}

export function useCreateAgent() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: CreateAgentPayload) => apiClient.createAgent(payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["agents"] });
    },
  });
}

export function useMetrics(period: "sprint" | "30d" | "all" = "sprint", service?: string) {
  return useQuery({
    queryKey: ["metrics", period, service],
    queryFn: () => apiClient.getMetrics(period, service),
  });
}

export function useEvents(params?: { actor_type?: string; q?: string; from?: string; to?: string }) {
  return useQuery({
    queryKey: ["events", params],
    queryFn: () => apiClient.getEvents(params),
  });
}

// --- Setup Wizard Hooks ---
export function useLearning(service?: string) {
  return useQuery({ queryKey: ["learning", service], queryFn: () => apiClient.getLearning(service) });
}

export function useAuthStatus() {
  return useQuery({ queryKey: ["auth-status"], queryFn: apiClient.getAuthStatus, staleTime: 60_000 });
}

export function usePeople(enabled = true) {
  return useQuery({ queryKey: ["people"], queryFn: apiClient.getPeople, enabled, retry: false });
}

export function useSettings() {
  return useQuery({ queryKey: ["settings"], queryFn: apiClient.getSettings });
}

export function useSettingsHistory() {
  return useQuery({ queryKey: ["settings-history"], queryFn: apiClient.getSettingsHistory });
}

export function useCheckSettings() {
  return useMutation({ mutationFn: apiClient.checkSettings });
}

export function useSaveSettings() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: apiClient.saveSettings,
    onSuccess: () => {
      for (const key of ["settings", "settings-history", "projects", "setup-status"]) {
        queryClient.invalidateQueries({ queryKey: [key] });
      }
    },
  });
}

export function useTestConnection() {
  return useMutation({
    mutationFn: ({ what, service }: { what: "jira" | "model" | "repo"; service?: string }) =>
      apiClient.testConnection(what, service),
  });
}

export function useProjects() {
  return useQuery({ queryKey: ["projects"], queryFn: apiClient.getProjects });
}

export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: apiClient.getHealth,
    refetchInterval: 30_000, // a health page should not go stale while it is open
  });
}

export function useSetupStatus() {
  return useQuery({
    queryKey: ["setup-status"],
    queryFn: apiClient.getSetupStatus,
  });
}

export function useTestJira() {
  return useMutation({
    mutationFn: (payload: JiraConfig) => apiClient.testJiraConnection(payload),
  });
}

export function useTestGithub() {
  return useMutation({
    mutationFn: (payload: GithubConfig) => apiClient.testGithubConnection(payload),
  });
}

export function useTestLangfuse() {
  return useMutation({
    mutationFn: (payload: LangfuseConfig) => apiClient.testLangfuseConnection(payload),
  });
}

export function useTestLlm() {
  return useMutation({
    mutationFn: (payload: LlmConfig) => apiClient.testLlmConnection(payload),
  });
}

export function useSaveSetupConfig() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: SetupConfig) => apiClient.saveSetupConfig(payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["setup-status"] });
    },
  });
}

// --- Golden Evals & Telemetry Hooks ---
export function useGoldenEvals() {
  return useQuery({
    queryKey: ["golden-evals"],
    queryFn: apiClient.getGoldenEvals,
  });
}

export function useRunGoldenEvals() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: apiClient.runGoldenEvals,
    onSuccess: (data) => {
      queryClient.setQueryData(["golden-evals"], data);
      queryClient.invalidateQueries({ queryKey: ["metrics"] });
    },
  });
}

export function useRedactPii() {
  return useMutation({
    mutationFn: (text: string) => apiClient.redactPii(text),
  });
}



