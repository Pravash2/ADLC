import { z } from "zod";

// --- Enums ---
export const StageSchema = z.enum([
  "plan",
  "design",
  "build",
  "test",
  "release",
  "monitor",
  "fix",
]);
export type Stage = z.infer<typeof StageSchema>;

export const WorkItemStatusSchema = z.enum([
  "queued",
  "running",
  "waiting_approval",
  "blocked",
  "done",
  "failed",
  "cancelled",
]);
export type WorkItemStatus = z.infer<typeof WorkItemStatusSchema>;

export const RunStatusSchema = z.enum([
  "queued",
  "running",
  "succeeded",
  "failed",
  "cancelled",
  "stopped_limit",
]);
export type RunStatus = z.infer<typeof RunStatusSchema>;

export const ArtifactKindSchema = z.enum([
  "spec",
  "design_spec",
  "pr",
  "test_report",
  "eval_report",
  "triage",
]);
export type ArtifactKind = z.infer<typeof ArtifactKindSchema>;

export const GateSchema = z.enum(["spec", "design", "merge", "release"]);
export type Gate = z.infer<typeof GateSchema>;

export const DecisionSchema = z.enum(["approved", "rejected", "changes_requested"]);
export type Decision = z.infer<typeof DecisionSchema>;

export const RoleSchema = z.enum(["admin", "approver", "viewer"]);
export type Role = z.infer<typeof RoleSchema>;

export const ActorTypeSchema = z.enum(["user", "agent", "system", "webhook"]);
export type ActorType = z.infer<typeof ActorTypeSchema>;

// Money decimal string regex: e.g. "0.38", "12.50", "0", "100"
export const DecimalMoneySchema = z.string().regex(/^\d+(\.\d+)?$/, "Must be a valid decimal string");

// --- Core Models ---
export const UserSchema = z.object({
  id: z.string().uuid(),
  email: z.string().email(),
  name: z.string().min(1),
  role: RoleSchema,
});
export type User = z.infer<typeof UserSchema>;

export const WorkItemSchema = z.object({
  id: z.string().uuid(),
  source: z.string(),
  external_key: z.string(),
  external_url: z.string().url(),
  title: z.string(),
  description: z.string(),
  repo: z.string(),
  epic: z.string(),
  sprint: z.string(),
  story_points: z.number().nullable().optional(),
  stage: StageSchema,
  status: WorkItemStatusSchema,
  branch_name: z.string().nullable().optional(),
  pr_url: z.string().url().nullable().optional(),
  patch_file: z.string().nullable().optional(), // a local pull request: the patch's file name
  ships_as: z.string().nullable().optional(), // e.g. "OTA update to Staging (ota/1.0.6)"
  trace_url: z.string().url().nullable().optional(), // the ticket's trace in Langfuse
  service: z.string().nullable().optional(), // its project; null until triage sorts it
  total_cost_usd: DecimalMoneySchema,
  cost_limit_usd: DecimalMoneySchema,
  created_at: z.string().datetime(),
  updated_at: z.string().datetime(),
});
export type WorkItem = z.infer<typeof WorkItemSchema>;

export const AgentSchema = z.object({
  id: z.string().uuid(),
  stage: StageSchema,
  name: z.string(),
  version: z.number().int(),
  model: z.string(),
  system_prompt: z.string(),
  allowed_tools: z.array(z.string()),
  max_steps: z.number().int(),
  cost_limit_usd: DecimalMoneySchema,
  is_active: z.boolean(),
  created_at: z.string().datetime(),
});
export type Agent = z.infer<typeof AgentSchema>;

export const RunSchema = z.object({
  id: z.string().uuid(),
  work_item_id: z.string().uuid(),
  agent_id: z.string().uuid(),
  stage: StageSchema,
  attempt: z.number().int(),
  status: RunStatusSchema,
  model: z.string(),
  input_tokens: z.number().int(),
  output_tokens: z.number().int(),
  cost_usd: DecimalMoneySchema,
  steps_used: z.number().int(),
  error: z.string().nullable().optional(),
  langfuse_trace_id: z.string().nullable().optional(),
  started_at: z.string().datetime(),
  ended_at: z.string().datetime().nullable().optional(),
  agent_seconds: z.number().nullable().optional(), // working time, without gate waits
});
export type Run = z.infer<typeof RunSchema>;

export const ArtifactSchema = z.object({
  id: z.string().uuid(),
  run_id: z.string().uuid(),
  work_item_id: z.string().uuid(),
  kind: ArtifactKindSchema,
  version: z.number().int(),
  content_md: z.string(),
  url: z.string().url().nullable().optional(),
  data: z.record(z.unknown()).nullable().optional(),
  created_at: z.string().datetime(),
});
export type Artifact = z.infer<typeof ArtifactSchema>;

export const ApprovalSchema = z.object({
  id: z.string().uuid(),
  work_item_id: z.string().uuid(),
  run_id: z.string().uuid(),
  artifact_id: z.string().uuid().nullable().optional(),
  gate: GateSchema,
  decision: DecisionSchema,
  comment: z.string().nullable().optional(),
  decided_by: UserSchema,
  decided_at: z.string().datetime(),
});
export type Approval = z.infer<typeof ApprovalSchema>;

export const EventSchema = z.object({
  id: z.string().uuid(),
  work_item_id: z.string().uuid().nullable().optional(),
  run_id: z.string().uuid().nullable().optional(),
  actor_type: ActorTypeSchema,
  actor_id: z.string(),
  action: z.string(),
  source: z.string(),
  payload: z.record(z.unknown()),
  created_at: z.string().datetime(),
});
export type Event = z.infer<typeof EventSchema>;

// --- Endpoint Responses ---
export const WorkItemDetailSchema = z.object({
  item: WorkItemSchema,
  runs: z.array(RunSchema),
  artifacts: z.array(ArtifactSchema),
  approvals: z.array(ApprovalSchema),
  events: z.array(EventSchema),
});
export type WorkItemDetail = z.infer<typeof WorkItemDetailSchema>;

export const SyncJiraResponseSchema = z.object({
  created: z.number().int(),
  updated: z.number().int(),
});
export type SyncJiraResponse = z.infer<typeof SyncJiraResponseSchema>;

export const StoryMetricSchema = z.object({
  external_key: z.string(),
  title: z.string(),
  minutes: z.number().nullable(), // null: no fix ready yet
  cost_usd: DecimalMoneySchema,
  runs: z.number().int(),
  human_edit_lines: z.number().int().nullable(), // null: not measured yet
  evals_passed: z.number().int().nullable(),
  evals_total: z.number().int().nullable(),
});
export type StoryMetric = z.infer<typeof StoryMetricSchema>;

export const MetricsResponseSchema = z.object({
  // null everywhere below means "not measured yet": show that, never a made-up number
  ticket_to_pr_median_min: z.number().nullable(),
  agent_done_share: z.number().nullable(),
  human_edit_rate: z.number().nullable(),
  escaped_bugs_per_story: z.number().nullable(),
  cost_per_story_usd: DecimalMoneySchema.nullable(),
  golden_eval_regressions: z.number().int().nullable(),
  per_story: z.array(StoryMetricSchema),
});
export type MetricsResponse = z.infer<typeof MetricsResponseSchema>;

export const SseLogEventSchema = z.object({
  time: z.string(),
  level: z.enum(["info", "warn", "error", "debug"]),
  message: z.string(),
});
export type SseLogEvent = z.infer<typeof SseLogEventSchema>;

export const ApiErrorSchema = z.object({
  detail: z.string(),
});
export type ApiError = z.infer<typeof ApiErrorSchema>;

// --- Request Payloads ---
export const StartRunPayloadSchema = z.object({
  stage: StageSchema,
});
export type StartRunPayload = z.infer<typeof StartRunPayloadSchema>;

export const CreateApprovalPayloadSchema = z
  .object({
    run_id: z.string().uuid(),
    artifact_id: z.string().uuid().optional(),
    gate: GateSchema,
    decision: DecisionSchema,
    comment: z.string().optional(),
  })
  .refine(
    (data) => {
      if (
        (data.decision === "rejected" || data.decision === "changes_requested") &&
        (!data.comment || data.comment.trim() === "")
      ) {
        return false;
      }
      return true;
    },
    {
      message: "Comment is required when decision is rejected or changes_requested",
      path: ["comment"],
    }
  );
export type CreateApprovalPayload = z.infer<typeof CreateApprovalPayloadSchema>;

export const CreateAgentPayloadSchema = z.object({
  stage: StageSchema,
  name: z.string().min(1),
  model: z.string().min(1),
  system_prompt: z.string().min(1),
  allowed_tools: z.array(z.string()),
  max_steps: z.number().int().positive(),
  cost_limit_usd: DecimalMoneySchema,
  is_active: z.boolean(),
});
export type CreateAgentPayload = z.infer<typeof CreateAgentPayloadSchema>;

// --- Setup Wizard Models ---
export const JiraConfigSchema = z.object({
  url: z.string().url("Must be a valid URL (e.g. https://your-site.atlassian.net)"),
  email: z.string().email("Must be a valid email address"),
  api_token: z.string().min(1, "API token is required"),
  project_key: z.string().min(1, "Project key is required (e.g. ADLC)"),
});
export type JiraConfig = z.infer<typeof JiraConfigSchema>;

export const GithubConfigSchema = z.object({
  repo_full_name: z.string().min(1, "Repository is required (e.g. owner/repo)"),
  default_branch: z.string().min(1, "Default branch is required (e.g. main)"),
  auth_method: z.enum(["pat", "app"]),
  token_or_key: z.string().min(1, "Token or App Private Key is required"),
  app_id: z.string().optional(),
});
export type GithubConfig = z.infer<typeof GithubConfigSchema>;

export const LangfuseConfigSchema = z.object({
  host: z.string().url("Must be a valid URL"),
  public_key: z.string().min(1, "Public key is required"),
  secret_key: z.string().min(1, "Secret key is required"),
});
export type LangfuseConfig = z.infer<typeof LangfuseConfigSchema>;

export const LlmConfigSchema = z.object({
  anthropic_api_key: z.string().min(1, "Anthropic API key is required"),
  openai_api_key: z.string().optional(),
  default_model: z.string().min(1, "Default model is required"),
  cost_limit_usd: DecimalMoneySchema,
});
export type LlmConfig = z.infer<typeof LlmConfigSchema>;

export const SetupConfigSchema = z.object({
  jira: JiraConfigSchema,
  github: GithubConfigSchema,
  langfuse: LangfuseConfigSchema,
  llm: LlmConfigSchema,
});
export type SetupConfig = z.infer<typeof SetupConfigSchema>;

export const ConnectionTestResultSchema = z.object({
  success: z.boolean(),
  message: z.string(),
  details: z.record(z.unknown()).optional(),
});
export type ConnectionTestResult = z.infer<typeof ConnectionTestResultSchema>;

export const SkillsAndToolsSchema = z.object({
  services: z.array(z.string()),
  service: z.string(),
  plan: z.array(z.object({ n: z.string(), name: z.string(), detail: z.string(), tag: z.string() })),
  connections: z.array(
    z.object({ name: z.string(), used_for: z.string(), access: z.string(), status: z.string() })
  ),
  skills: z.array(
    z.object({
      file: z.string(),
      body: z.string(),
      updated: z.string(),
      applies_to: z.array(z.string()).optional(),
      generated: z.string().optional(),
    })
  ),
});
export type SkillsAndTools = z.infer<typeof SkillsAndToolsSchema>;

// One project card: a service in adlc.yaml and what its tickets are doing now.
export const ProjectSchema = z.object({
  name: z.string(),
  repo: z.string(),
  ships_as: z.string().nullable(),
  setup_problem: z.string().nullable(), // why ADLC cannot fix this repo yet; null when ready
  tickets: z.number().int(),
  waiting_for_you: z.number().int(),
  running: z.number().int(),
  done: z.number().int(),
  spent_usd: DecimalMoneySchema,
});
export type Project = z.infer<typeof ProjectSchema>;

// Settings: the fields of adlc.yaml the dashboard may edit. Keys say only set or not set.
const ServiceSettingsSchema = z.object({
  repo: z.string(),
  target_branch: z.string(),
  test_command: z.array(z.string()),
  lint_command: z.array(z.string()),
  typecheck_command: z.array(z.string()),
  blocked_paths: z.array(z.string()),
  approvers: z.array(z.string()),
  accept_reports: z.boolean(),
});
export type ServiceSettings = z.infer<typeof ServiceSettingsSchema>;

export const SettingsSchema = z.object({
  global: z.object({
    mode: z.enum(["full", "rca_only"]),
    run_usd: DecimalMoneySchema,
    day_usd: DecimalMoneySchema,
    approvers: z.array(z.string()),
    gate_timeout_days: z.number().int(),
  }),
  services: z.record(ServiceSettingsSchema),
  keys: z.array(z.object({ name: z.string(), set: z.boolean() })),
  file: z.string(),
});
export type Settings = z.infer<typeof SettingsSchema>;

// What the Add project wizard sends. Empty commands mean: the usual ones for the language.
export interface NewProject {
  name: string;
  repo: string;
  repo_path: string;
  language: "python" | "node";
  target_branch: string;
  error_kind: "sentry" | "elastic";
  error_project: string;
  sandbox_image: string;
  test_command: string[];
  lint_command: string[];
  typecheck_command: string[];
  approvers: string[];
  accept_reports: boolean;
  skills?: string[]; // names from the repo scan to save; left out: all of them
}

// What scanning a repo drafts: the branch fixes should go to, and the skills.
export const RepoScanSchema = z.object({
  target_branch: z.string(),
  branch_reason: z.string(),
  skills: z.array(
    z.object({
      name: z.string(),
      applies_to: z.array(z.string()),
      detected_from: z.array(z.string()),
      body: z.string(),
    })
  ),
});
export type RepoScan = z.infer<typeof RepoScanSchema>;

export interface SettingsChange {
  path: string[];
  value: unknown;
}

const DiffEntrySchema = z.object({ path: z.array(z.string()), old: z.unknown(), new: z.unknown() });
export type DiffEntry = z.infer<typeof DiffEntrySchema>;
export const SettingsCheckSchema = z.object({ diff: z.array(DiffEntrySchema), problems: z.array(z.string()) });
export const SettingsSaveSchema = z.object({ diff: z.array(DiffEntrySchema), restart: z.boolean() });
export const SettingsHistorySchema = z.array(
  z.object({ by: z.string().nullable(), at: z.string(), diff: z.array(DiffEntrySchema) })
);
export const TestResultSchema = z.object({ ok: z.boolean(), message: z.string() });
export type TestResult = z.infer<typeof TestResultSchema>;

// Learning (phase F): what the gates teach. Suggestions come from keywords, not a model.
export const LearningSchema = z.object({
  decisions: z.number(),
  gates: z.array(
    z.object({ gate: z.string(), approved: z.number(), rejected: z.number(), changes_requested: z.number() })
  ),
  first_try_rate: z.number().nullable(),
  reasons: z.array(
    z.object({ ticket: z.string(), gate: z.string(), decision: z.string(), comment: z.string(), by: z.string(), at: z.string() })
  ),
  themes: z.array(
    z.object({ code: z.string(), label: z.string(), count: z.number(), tickets: z.array(z.string()), suggestion: z.string() })
  ),
  unmatched: z.number(),
});
export type Learning = z.infer<typeof LearningSchema>;

// Login (phase D). mode "off" is single-user: everyone is signed in.
export const AuthStatusSchema = z.object({
  mode: z.enum(["off", "password"]),
  signed_in: z.boolean(),
  user: z.object({ id: z.string(), email: z.string(), name: z.string(), role: z.string() }).optional(),
  must_change: z.boolean().optional(),
});
export type AuthStatus = z.infer<typeof AuthStatusSchema>;

export const PersonSchema = z.object({
  id: z.string(),
  email: z.string(),
  name: z.string(),
  role: z.enum(["admin", "approver", "viewer"]),
  can_sign_in: z.boolean(),
  locked: z.boolean(),
  last_login_at: z.string().nullable(),
});
export type Person = z.infer<typeof PersonSchema>;
export const TemporaryPasswordSchema = z.object({
  id: z.string(),
  email: z.string(),
  name: z.string(),
  role: z.string(),
  temporary_password: z.string(),
});

export const HealthSchema = z.object({
  ok: z.boolean(),
  checks: z.array(z.object({ name: z.string(), ok: z.boolean(), detail: z.string() })),
  checked_at: z.string(),
});
export type Health = z.infer<typeof HealthSchema>;

export const SetupStatusSchema = z.object({
  jira_connected: z.boolean(),
  github_connected: z.boolean(),
  langfuse_connected: z.boolean(),
  llm_configured: z.boolean(),
  is_complete: z.boolean(),
  missing: z.array(z.string()).optional(), // what this setup still needs, in plain words
  intake_label: z.string().optional(), // the Jira label that hands a bug to ADLC
  config: SetupConfigSchema.optional(),
});
export type SetupStatus = z.infer<typeof SetupStatusSchema>;

// --- Golden Evals & Telemetry Schemas ---
export const CaseResultSchema = z.object({
  question_id: z.string(),
  topic: z.string(),
  passed: z.boolean(),
  citation_score: z.number(),
  principle_score: z.number(),
  has_forbidden_citation: z.boolean(),
  missing_citations: z.array(z.string()),
  matched_citations: z.array(z.string()),
  matched_principles: z.array(z.string()),
  missing_principles: z.array(z.string()),
  notes: z.string(),
});
export type CaseResult = z.infer<typeof CaseResultSchema>;

export const GoldenEvalReportSchema = z.object({
  total_cases: z.number(),
  passed_cases: z.number(),
  failed_cases: z.number(),
  pass_rate_pct: z.number(),
  average_citation_score: z.number(),
  regressions_count: z.number(),
  is_passing: z.boolean(),
  results: z.array(CaseResultSchema),
  markdown_report: z.string().optional(),
});
export type GoldenEvalReport = z.infer<typeof GoldenEvalReportSchema>;

export const RedactPiiResultSchema = z.object({
  redacted_text: z.string().nullable().optional(),
  findings: z.array(
    z.object({
      kind: z.string(),
      original: z.string(),
      redacted: z.string(),
      start: z.number(),
      end: z.number(),
    })
  ),
  has_pii: z.boolean(),
});
export type RedactPiiResult = z.infer<typeof RedactPiiResultSchema>;



