import {
  UserSchema,
  User,
  WorkItemSchema,
  WorkItem,
  WorkItemDetailSchema,
  WorkItemDetail,
  RunSchema,
  Run,
  ApprovalSchema,
  Approval,
  AgentSchema,
  Agent,
  SyncJiraResponseSchema,
  SyncJiraResponse,
  MetricsResponseSchema,
  MetricsResponse,
  EventSchema,
  Event,
  StartRunPayload,
  CreateApprovalPayload,
  CreateAgentPayload,
  JiraConfig,
  GithubConfig,
  LangfuseConfig,
  LlmConfig,
  SetupConfig,
  ConnectionTestResultSchema,
  SetupStatusSchema,
  HealthSchema,
  ProjectSchema,
  SettingsSchema,
  AuthStatusSchema,
  LearningSchema,
  PersonSchema,
  TemporaryPasswordSchema,
  SettingsCheckSchema,
  RepoScanSchema,
  SettingsSaveSchema,
  SettingsHistorySchema,
  TestResultSchema,
  SettingsChange,
  NewProject,
  SkillsAndToolsSchema,
  GoldenEvalReportSchema,
  RedactPiiResultSchema,
} from "./schemas";
import { z } from "zod";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "/api/v1";

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(`API Error ${status}: ${detail}`);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

async function request<T>(
  endpoint: string,
  schema: z.ZodSchema<T>,
  options: RequestInit = {}
): Promise<T> {
  const url = `${API_BASE}${endpoint.startsWith("/") ? endpoint : `/${endpoint}`}`;
  const headers = new Headers(options.headers || {});

  if (!headers.has("Accept")) {
    headers.set("Accept", "application/json");
  }
  if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(url, {
    ...options,
    headers,
  });

  // Signed out (or the session ended): go to the login page, except from the login calls.
  if (response.status === 401 && !endpoint.startsWith("/auth/") && typeof window !== "undefined") {
    if (window.location.pathname !== "/login") window.location.assign("/login");
  }

  if (!response.ok) {
    let detail = `Request failed with status ${response.status}`;
    try {
      const errJson = await response.json();
      if (errJson && typeof errJson.detail === "string") {
        detail = errJson.detail;
      }
    } catch {
      // Non-json error
    }
    throw new ApiError(response.status, detail);
  }

  const json = await response.json();
  const parsed = schema.safeParse(json);
  if (!parsed.success) {
    console.error("API response schema validation failure for", url, parsed.error.format());
    throw new Error(
      `Schema validation failed for ${endpoint}: ${parsed.error.errors
        .map((e) => `${e.path.join(".")}: ${e.message}`)
        .join("; ")}`
    );
  }

  return parsed.data;
}

export const apiClient = {
  // GET /me
  getCurrentUser: () => request("/me", UserSchema),

  // GET /work-items?stage=&status=&epic=&q=
  getWorkItems: (params?: { stage?: string; status?: string; epic?: string; q?: string; service?: string }) => {
    const query = new URLSearchParams();
    if (params?.service) query.set("service", params.service);
    if (params?.stage) query.set("stage", params.stage);
    if (params?.status) query.set("status", params.status);
    if (params?.epic) query.set("epic", params.epic);
    if (params?.q) query.set("q", params.q);
    const qs = query.toString();
    return request(`/work-items${qs ? `?${qs}` : ""}`, z.array(WorkItemSchema));
  },

  // GET /work-items/{id}
  getWorkItemDetail: (id: string) => request(`/work-items/${id}`, WorkItemDetailSchema),

  // POST /work-items/{id}/runs body { stage }
  startRun: (id: string, payload: StartRunPayload) =>
    request(`/work-items/${id}/runs`, RunSchema, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // POST /approvals body { run_id, artifact_id?, gate, decision, comment? }
  createApproval: (payload: CreateApprovalPayload) =>
    request("/approvals", ApprovalSchema, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // POST /sync/jira
  syncJira: () =>
    request("/sync/jira", SyncJiraResponseSchema, {
      method: "POST",
    }),

  // GET /skills-and-tools?service=  the plan, tools and skills for one service
  getSkillsAndTools: (service?: string) =>
    request(
      `/skills-and-tools${service ? `?service=${encodeURIComponent(service)}` : ""}`,
      SkillsAndToolsSchema
    ),

  // GET /agents
  getAgents: () => request("/agents", z.array(AgentSchema)),

  // GET /agents/{name}/versions
  getAgentVersions: (name: string) =>
    request(`/agents/${encodeURIComponent(name)}/versions`, z.array(AgentSchema)),

  // POST /agents body (Agent fields without id/version)
  createAgent: (payload: CreateAgentPayload) =>
    request("/agents", AgentSchema, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // GET /metrics?period=sprint|30d|all
  getMetrics: (period: "sprint" | "30d" | "all" = "sprint", service?: string) =>
    request(
      `/metrics?period=${period}${service ? `&service=${encodeURIComponent(service)}` : ""}`,
      MetricsResponseSchema
    ),

  getProjects: () => request("/projects", z.array(ProjectSchema)),

  getLearning: (service?: string) =>
    request(`/learning${service ? `?service=${encodeURIComponent(service)}` : ""}`, LearningSchema),
  getAuthStatus: () => request("/auth/status", AuthStatusSchema),
  login: (email: string, password: string) =>
    request("/auth/login", z.object({ must_change: z.boolean() }).passthrough(), {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  logout: () => request("/auth/logout", z.object({ signed_out: z.boolean() }), { method: "POST", body: "{}" }),
  changePassword: (current: string, next: string) =>
    request("/auth/password", z.object({ changed: z.boolean() }), {
      method: "POST",
      body: JSON.stringify({ current, new: next }),
    }),
  getPeople: () => request("/users", z.array(PersonSchema)),
  addPerson: (person: { email: string; name: string; role: string }) =>
    request("/users", TemporaryPasswordSchema, { method: "POST", body: JSON.stringify(person) }),
  resetPerson: (id: string) =>
    request(`/users/${encodeURIComponent(id)}/reset`, TemporaryPasswordSchema, { method: "POST", body: "{}" }),

  checkProject: (project: NewProject) =>
    request("/projects/check", SettingsCheckSchema, { method: "POST", body: JSON.stringify(project) }),
  scanRepo: (repo_path: string) =>
    request("/projects/scan", RepoScanSchema, { method: "POST", body: JSON.stringify({ repo_path }) }),
  addProject: (project: NewProject) =>
    request("/projects", z.object({ name: z.string(), restart: z.boolean(), skills: z.array(z.string()).optional() }), {
      method: "POST",
      body: JSON.stringify(project),
    }),

  getSettings: () => request("/settings", SettingsSchema),
  checkSettings: (changes: SettingsChange[]) =>
    request("/settings/check", SettingsCheckSchema, { method: "POST", body: JSON.stringify({ changes }) }),
  saveSettings: (changes: SettingsChange[]) =>
    request("/settings", SettingsSaveSchema, { method: "POST", body: JSON.stringify({ changes }) }),
  getSettingsHistory: () => request("/settings/history", SettingsHistorySchema),
  testConnection: (what: "jira" | "model" | "repo", service?: string) =>
    request(
      `/settings/test/${what}${service ? `?service=${encodeURIComponent(service)}` : ""}`,
      TestResultSchema,
      { method: "POST", body: "{}" }
    ),

  // GET /events?actor_type=&q=&from=&to=
  getEvents: (params?: { actor_type?: string; q?: string; from?: string; to?: string }) => {
    const query = new URLSearchParams();
    if (params?.actor_type) query.set("actor_type", params.actor_type);
    if (params?.q) query.set("q", params.q);
    if (params?.from) query.set("from", params.from);
    if (params?.to) query.set("to", params.to);
    const qs = query.toString();
    return request(`/events${qs ? `?${qs}` : ""}`, z.array(EventSchema));
  },

  // GET /events/export.csv
  getExportCsvUrl: () => `${API_BASE}/events/export.csv`,

  // Stream URL for EventSource
  getRunStreamUrl: (id: string) => `${API_BASE}/runs/${id}/stream`,

  // --- Setup Wizard ---
  getSetupStatus: () => request("/setup/status", SetupStatusSchema),
  getHealth: () => request("/health", HealthSchema),

  testJiraConnection: (payload: JiraConfig) =>
    request("/setup/test-jira", ConnectionTestResultSchema, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  testGithubConnection: (payload: GithubConfig) =>
    request("/setup/test-github", ConnectionTestResultSchema, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  testLangfuseConnection: (payload: LangfuseConfig) =>
    request("/setup/test-langfuse", ConnectionTestResultSchema, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  testLlmConnection: (payload: LlmConfig) =>
    request("/setup/test-llm", ConnectionTestResultSchema, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  saveSetupConfig: (payload: SetupConfig) =>
    request("/setup/save", SetupStatusSchema, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // --- Golden Evals & Telemetry ---
  getGoldenEvals: () => request("/evals/golden", GoldenEvalReportSchema),

  runGoldenEvals: () =>
    request("/evals/golden/run", GoldenEvalReportSchema, {
      method: "POST",
      body: JSON.stringify({}),
    }),

  redactPii: (text: string) =>
    request("/telemetry/pii/redact", RedactPiiResultSchema, {
      method: "POST",
      body: JSON.stringify({ text }),
    }),
};

