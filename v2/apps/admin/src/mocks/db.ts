import {
  User,
  WorkItem,
  Agent,
  Run,
  Artifact,
  Approval,
  Event,
  MetricsResponse,
  Stage,
  Gate,
  Decision,
  SetupConfig,
  SetupStatus,
  JiraConfig,
  GithubConfig,
  LangfuseConfig,
  LlmConfig,
  ConnectionTestResult,
  GoldenEvalReport,
} from "@/lib/api/schemas";

export const mockUsers: Record<string, User> = {
  current: {
    id: "c82b0e9f-7a4f-4d3e-953e-51c3182d0001",
    email: "pravash@pocketcounsel.ai",
    name: "Pravash",
    role: "approver",
  },
  admin: {
    id: "a1111111-7a4f-4d3e-953e-51c3182d0002",
    email: "admin@pocketcounsel.ai",
    name: "Admin User",
    role: "admin",
  },
  viewer: {
    id: "b2222222-7a4f-4d3e-953e-51c3182d0003",
    email: "viewer@pocketcounsel.ai",
    name: "Legal Auditor",
    role: "viewer",
  },
};

export const mockAgents: Agent[] = [
  {
    id: "f01a0000-0000-0000-0000-000000000001",
    stage: "plan",
    name: "Spec Planning Agent",
    version: 3,
    model: "claude-3-5-sonnet-20241022",
    system_prompt: `You are an expert Indian Law legal-tech systems architect. 
Analyze Jira tickets for the PocketCounsel legal platform (BNSS, BNS, BSA, Constitution of India).
Generate detailed technical specifications, database migrations, retrieval pipelines, and verifiable acceptance criteria.`,
    allowed_tools: ["jira_read", "confluence_read", "qdrant_inspect", "github_search"],
    max_steps: 25,
    cost_limit_usd: "1.50",
    is_active: true,
    created_at: "2026-11-10T09:00:00Z",
  },
  {
    id: "f01a0000-0000-0000-0000-000000000002",
    stage: "plan",
    name: "Spec Planning Agent",
    version: 2,
    model: "claude-3-5-sonnet-20240620",
    system_prompt: "Earlier version of Spec Planning Agent for Indian legal search.",
    allowed_tools: ["jira_read", "github_search"],
    max_steps: 20,
    cost_limit_usd: "2.00",
    is_active: false,
    created_at: "2026-10-15T09:00:00Z",
  },
  {
    id: "f01a0000-0000-0000-0000-000000000003",
    stage: "build",
    name: "Legal Coding Agent",
    version: 5,
    model: "claude-3-5-sonnet-20241022",
    system_prompt: `You are a Senior Python & FastAPI developer for PocketCounsel.
Strict rules:
1. All changes must be on adlc/ branches only.
2. Ensure strict Pydantic v2 schemas and Qdrant vector retrieval accuracy.
3. Validate all Bharatiya Nyaya Sanhita (BNS) section references against the official gazette dataset.
4. Repro tests must be committed before applying any fix.`,
    allowed_tools: ["code_search", "git_branch", "git_commit", "fastapi_test_runner", "sentry_read"],
    max_steps: 40,
    cost_limit_usd: "4.00",
    is_active: true,
    created_at: "2026-11-15T10:00:00Z",
  },
  {
    id: "f01a0000-0000-0000-0000-000000000004",
    stage: "test",
    name: "Indian Law Verification Agent",
    version: 2,
    model: "claude-3-5-haiku-20241022",
    system_prompt: `Execute legal QA test suites:
- Repro test execution
- Unit + Linting (ruff, mypy)
- Golden evaluation regression checks against 40 landmark Supreme Court citation cases.`,
    allowed_tools: ["pytest", "ruff", "mypy", "golden_eval_suite"],
    max_steps: 30,
    cost_limit_usd: "2.50",
    is_active: true,
    created_at: "2026-11-18T14:00:00Z",
  },
  {
    id: "f01a0000-0000-0000-0000-000000000005",
    stage: "release",
    name: "PR Gate & Release Agent",
    version: 1,
    model: "claude-3-5-haiku-20241022",
    system_prompt: "Prepares pull request descriptions, aggregates test outputs, and links Jira tickets.",
    allowed_tools: ["github_pr_create", "jira_comment"],
    max_steps: 15,
    cost_limit_usd: "0.80",
    is_active: true,
    created_at: "2026-11-12T11:00:00Z",
  },
];

export const mockWorkItems: WorkItem[] = [
  {
    id: "d0100000-0000-0000-0000-000000000014",
    source: "jira",
    external_key: "SCRUM-14",
    external_url: "https://pocketcounsel.atlassian.net/browse/SCRUM-14",
    title: "Show only the sections the answer actually cites",
    description: "In the legal research answer pane, the citations tray currently lists all top-k retrieved sections from Qdrant, even when the LLM synthesis only referred to 1 or 2 specific sections of Bharatiya Nagarik Suraksha Sanhita (BNSS). Filter the rendered citations to only explicitly cited provisions.",
    repo: "pocketcounsel/ai-server",
    epic: "Legal Precision",
    sprint: "Sprint 42",
    story_points: 3,
    stage: "plan",
    status: "waiting_approval",
    branch_name: "adlc/SCRUM-14-cited-sections-only",
    pr_url: null,
    total_cost_usd: "0.42",
    cost_limit_usd: "2.50",
    created_at: "2026-11-20T08:30:00Z",
    updated_at: "2026-11-22T06:15:00Z",
  },
  {
    id: "d0100000-0000-0000-0000-000000000038",
    source: "jira",
    external_key: "SCRUM-38",
    external_url: "https://pocketcounsel.atlassian.net/browse/SCRUM-38",
    title: "500 error on /answer when no state is selected",
    description: "Release 1.4.2 made state optional in /answer request. The coverage check still reads COVERAGE[state] without a None guard, causing KeyError: None and unhandled 500 error.",
    repo: "pocketcounsel/ai-server",
    epic: "Reliability & Crash Fixes",
    sprint: "Sprint 42",
    story_points: 5,
    stage: "build",
    status: "running",
    branch_name: "adlc/SCRUM-38-no-state",
    pr_url: null,
    total_cost_usd: "1.06",
    cost_limit_usd: "4.00",
    created_at: "2026-11-21T10:40:00Z",
    updated_at: "2026-11-22T08:45:00Z",
  },
  {
    id: "d0100000-0000-0000-0000-000000000037",
    source: "jira",
    external_key: "SCRUM-37",
    external_url: "https://pocketcounsel.atlassian.net/browse/SCRUM-37",
    title: "Wrong Act name shown for BNSS sections",
    description: "When citing Section 482 equivalent in Bharatiya Nagarik Suraksha Sanhita (BNSS Sec 528), the UI badge displays 'Code of Criminal Procedure 1973' instead of 'Bharatiya Nagarik Suraksha Sanhita 2023'.",
    repo: "pocketcounsel/web-client",
    epic: "BNSS Migration",
    sprint: "Sprint 42",
    story_points: 2,
    stage: "test",
    status: "waiting_approval",
    branch_name: "adlc/SCRUM-37-act-name-mapping",
    pr_url: "https://github.com/pocketcounsel/web-client/pull/51",
    total_cost_usd: "1.35",
    cost_limit_usd: "3.00",
    created_at: "2026-11-19T11:00:00Z",
    updated_at: "2026-11-22T07:20:00Z",
  },
  {
    id: "d0100000-0000-0000-0000-000000000041",
    source: "jira",
    external_key: "SCRUM-41",
    external_url: "https://pocketcounsel.atlassian.net/browse/SCRUM-41",
    title: "TypeError in the Hindi translate step",
    description: "Sentry alert: 37 events across 9 users. Non-string tokens encountered in streaming translation response during Hindi query interpretation.",
    repo: "pocketcounsel/ai-server",
    epic: "Multilingual Support",
    sprint: "Sprint 42",
    story_points: 3,
    stage: "plan",
    status: "queued",
    branch_name: null,
    pr_url: null,
    total_cost_usd: "0.00",
    cost_limit_usd: "2.00",
    created_at: "2026-11-22T05:00:00Z",
    updated_at: "2026-11-22T05:00:00Z",
  },
  {
    id: "d0100000-0000-0000-0000-000000000040",
    source: "jira",
    external_key: "SCRUM-40",
    external_url: "https://pocketcounsel.atlassian.net/browse/SCRUM-40",
    title: "p95 answer latency far above local baseline",
    description: "Cloud Monitoring shows p95 latency at 8.4s in production compared to 1.8s in staging. 5 of 7 evidence gathering agents completed diagnostic passes.",
    repo: "pocketcounsel/ai-server",
    epic: "Performance",
    sprint: "Sprint 42",
    story_points: 5,
    stage: "plan",
    status: "running",
    branch_name: "adlc/SCRUM-40-latency-diag",
    pr_url: null,
    total_cost_usd: "0.22",
    cost_limit_usd: "3.50",
    created_at: "2026-11-22T04:30:00Z",
    updated_at: "2026-11-22T08:30:00Z",
  },
  {
    id: "d0100000-0000-0000-0000-000000000035",
    source: "jira",
    external_key: "SCRUM-35",
    external_url: "https://pocketcounsel.atlassian.net/browse/SCRUM-35",
    title: "Coverage banner lists a section twice",
    description: "Deduplicate statutory citations in UI preview banner when multiple chunks match the same section number.",
    repo: "pocketcounsel/web-client",
    epic: "Legal Precision",
    sprint: "Sprint 41",
    story_points: 1,
    stage: "release",
    status: "done",
    branch_name: "adlc/SCRUM-35-dedup",
    pr_url: "https://github.com/pocketcounsel/web-client/pull/48",
    total_cost_usd: "0.85",
    cost_limit_usd: "2.00",
    created_at: "2026-11-18T10:00:00Z",
    updated_at: "2026-11-21T16:00:00Z",
  },
  {
    id: "d0100000-0000-0000-0000-000000000029",
    source: "jira",
    external_key: "SCRUM-29",
    external_url: "https://pocketcounsel.atlassian.net/browse/SCRUM-29",
    title: "Tune Qdrant search settings and sync docs",
    description: "Adjust HNSW ef_search parameter to 128 for Indian penal code embeddings and refresh high-court judgments index.",
    repo: "pocketcounsel/ai-server",
    epic: "Search Accuracy",
    sprint: "Sprint 41",
    story_points: 3,
    stage: "build",
    status: "done",
    branch_name: "adlc/SCRUM-29-qdrant-tuning",
    pr_url: "https://github.com/pocketcounsel/ai-server/pull/34",
    total_cost_usd: "1.80",
    cost_limit_usd: "4.00",
    created_at: "2026-11-15T09:00:00Z",
    updated_at: "2026-11-18T12:00:00Z",
  },
  {
    id: "d0100000-0000-0000-0000-000000000042",
    source: "jira",
    external_key: "SCRUM-42",
    external_url: "https://pocketcounsel.atlassian.net/browse/SCRUM-42",
    title: "Share sheet is empty on Android 15",
    description: "Reported in mobile client: sharing legal judgment summary fails to resolve intent filters on Android 15 previews.",
    repo: "pocketcounsel/mobile-app",
    epic: "Mobile App",
    sprint: "Sprint 42",
    story_points: 2,
    stage: "plan",
    status: "queued",
    branch_name: null,
    pr_url: null,
    total_cost_usd: "0.00",
    cost_limit_usd: "2.00",
    created_at: "2026-11-22T06:00:00Z",
    updated_at: "2026-11-22T06:00:00Z",
  },
];

export const mockRuns: Run[] = [
  {
    id: "e0100000-0000-0000-0000-000000000014",
    work_item_id: "d0100000-0000-0000-0000-000000000014",
    agent_id: "f01a0000-0000-0000-0000-000000000001",
    stage: "plan",
    attempt: 1,
    status: "succeeded",
    model: "claude-3-5-sonnet-20241022",
    input_tokens: 12450,
    output_tokens: 2840,
    cost_usd: "0.42",
    steps_used: 8,
    error: null,
    langfuse_trace_id: "trace_plan_scrum_14_89df",
    started_at: "2026-11-20T08:35:00Z",
    ended_at: "2026-11-20T08:41:00Z",
  },
  {
    id: "e0100000-0000-0000-0000-000000000038",
    work_item_id: "d0100000-0000-0000-0000-000000000038",
    agent_id: "f01a0000-0000-0000-0000-000000000003",
    stage: "build",
    attempt: 2,
    status: "running",
    model: "claude-3-5-sonnet-20241022",
    input_tokens: 24100,
    output_tokens: 4120,
    cost_usd: "1.06",
    steps_used: 16,
    error: null,
    langfuse_trace_id: "trace_build_scrum_38_91ab",
    started_at: "2026-11-22T08:30:00Z",
    ended_at: null,
  },
  {
    id: "e0100000-0000-0000-0000-000000000037",
    work_item_id: "d0100000-0000-0000-0000-000000000037",
    agent_id: "f01a0000-0000-0000-0000-000000000004",
    stage: "test",
    attempt: 1,
    status: "succeeded",
    model: "claude-3-5-haiku-20241022",
    input_tokens: 18900,
    output_tokens: 3100,
    cost_usd: "1.35",
    steps_used: 14,
    error: null,
    langfuse_trace_id: "trace_test_scrum_37_33ee",
    started_at: "2026-11-22T06:50:00Z",
    ended_at: "2026-11-22T07:15:00Z",
  },
];

export const mockArtifacts: Artifact[] = [
  {
    id: "a0100000-0000-0000-0000-000000000014",
    run_id: "e0100000-0000-0000-0000-000000000014",
    work_item_id: "d0100000-0000-0000-0000-000000000014",
    kind: "spec",
    version: 1,
    content_md: `## Specification: Show Only Cited Sections in Legal Citations Tray

### Overview
Currently, \`/answer\` pipeline returns top-8 retrieved legal chunks from Qdrant. The UI citations tray renders all 8 provisions even when the synthesis only explicitly mentions 1 or 2 provisions (e.g. BNSS Section 528). This clutters the interface for advocates and legal researchers.

### Acceptance Criteria
- [x] **Criterion 1**: The citations tray only displays statutory sections that appear in the LLM's final response references map.
- [x] **Criterion 2**: Uncited retrieved sections are kept in the telemetry payload for debugging but excluded from the user-facing \`citations\` response array.
- [x] **Criterion 3**: If zero explicit citations are detected, show the statutory disclaimer with a fallback view link rather than an empty box.
- [x] **Criterion 4**: Unit tests in \`tests/test_citations_filter.py\` pass with 100% test coverage on edge cases (repeats, sub-clauses, Bharatiya Nyaya Sanhita amendments).

### Proposed Architecture & File Changes
\`\`\`python
# services/answer/pipeline.py
def filter_active_citations(all_retrieved: list[StatuteChunk], cited_keys: set[str]) -> list[StatuteChunk]:
    return [c for c in all_retrieved if c.section_id in cited_keys]
\`\`\`
`,
    url: null,
    data: {
      affected_files: ["services/answer/pipeline.py", "tests/test_citations_filter.py"],
      estimated_lines: 48,
    },
    created_at: "2026-11-20T08:41:00Z",
  },
  {
    id: "a0100000-0000-0000-0000-000000000038",
    run_id: "e0100000-0000-0000-0000-000000000038",
    work_item_id: "d0100000-0000-0000-0000-000000000038",
    kind: "test_report",
    version: 2,
    content_md: `### Repro Test Report
- **Repro test**: \`tests/test_answer_no_state.py\` -> **PASS**
- **Unit + Lint**: 214 / 214 tests passing
- **Golden evals**: 31 / 40 running in parallel
`,
    url: null,
    data: {
      tests_passed: 214,
      tests_total: 214,
    },
    created_at: "2026-11-22T08:40:00Z",
  },
];

export const mockApprovals: Approval[] = [];

export const mockEvents: Event[] = [
  {
    id: "b0100000-0000-0000-0000-000000000001",
    work_item_id: "d0100000-0000-0000-0000-000000000038",
    run_id: "e0100000-0000-0000-0000-000000000038",
    actor_type: "agent",
    actor_id: "f01a0000-0000-0000-0000-000000000003",
    action: "run.validation_loop",
    source: "adlc/engine",
    payload: {
      attempt: 2,
      tests_passed: 214,
      file: "coverage/check.py",
      diff: "Added None check before COVERAGE dictionary lookup",
    },
    created_at: "2026-11-22T08:42:00Z",
  },
  {
    id: "b0100000-0000-0000-0000-000000000002",
    work_item_id: "d0100000-0000-0000-0000-000000000014",
    run_id: "e0100000-0000-0000-0000-000000000014",
    actor_type: "agent",
    actor_id: "f01a0000-0000-0000-0000-000000000001",
    action: "spec.generated",
    source: "adlc/spec_planner",
    payload: {
      version: 1,
      artifact_id: "a0100000-0000-0000-0000-000000000014",
      status: "waiting_approval",
    },
    created_at: "2026-11-20T08:41:00Z",
  },
  {
    id: "b0100000-0000-0000-0000-000000000003",
    work_item_id: "d0100000-0000-0000-0000-000000000037",
    run_id: "e0100000-0000-0000-0000-000000000037",
    actor_type: "agent",
    actor_id: "f01a0000-0000-0000-0000-000000000005",
    action: "pr.opened",
    source: "github",
    payload: {
      pr_url: "https://github.com/pocketcounsel/web-client/pull/51",
      pr_number: 51,
      title: "fix: display BNSS statutory act title instead of CrPC",
    },
    created_at: "2026-11-22T07:18:00Z",
  },
  {
    id: "b0100000-0000-0000-0000-000000000004",
    work_item_id: null,
    run_id: null,
    actor_type: "system",
    actor_id: "jira-webhook-sync",
    action: "jira.synced",
    source: "webhook",
    payload: {
      tickets_fetched: 8,
      updated_count: 2,
    },
    created_at: "2026-11-22T08:00:00Z",
  },
];

export const mockMetrics: Record<string, MetricsResponse> = {
  sprint: {
    ticket_to_pr_median_min: 34,
    agent_done_share: 0.82,
    human_edit_rate: 0.14,
    escaped_bugs_per_story: 0.08,
    cost_per_story_usd: "1.18",
    golden_eval_regressions: 0,
    per_story: [
      {
        external_key: "SCRUM-14",
        title: "Show only the sections the answer actually cites",
        minutes: 28,
        cost_usd: "0.42",
        runs: 1,
        human_edit_lines: 0,
        evals_passed: 40,
        evals_total: 40,
      },
      {
        external_key: "SCRUM-38",
        title: "500 error on /answer when no state is selected",
        minutes: 34,
        cost_usd: "1.06",
        runs: 2,
        human_edit_lines: 4,
        evals_passed: 38,
        evals_total: 40,
      },
      {
        external_key: "SCRUM-37",
        title: "Wrong Act name shown for BNSS sections",
        minutes: 42,
        cost_usd: "1.35",
        runs: 2,
        human_edit_lines: 6,
        evals_passed: 40,
        evals_total: 40,
      },
      {
        external_key: "SCRUM-35",
        title: "Coverage banner lists a section twice",
        minutes: 19,
        cost_usd: "0.85",
        runs: 1,
        human_edit_lines: 0,
        evals_passed: 40,
        evals_total: 40,
      },
      {
        external_key: "SCRUM-29",
        title: "Tune Qdrant search settings and sync docs",
        minutes: 52,
        cost_usd: "1.80",
        runs: 3,
        human_edit_lines: 12,
        evals_passed: 40,
        evals_total: 40,
      },
    ],
  },
  "30d": {
    ticket_to_pr_median_min: 44,
    agent_done_share: 0.78,
    human_edit_rate: 0.18,
    escaped_bugs_per_story: 0.12,
    cost_per_story_usd: "1.45",
    golden_eval_regressions: 0,
    per_story: [
      {
        external_key: "SCRUM-14",
        title: "Show only the sections the answer actually cites",
        minutes: 28,
        cost_usd: "0.42",
        runs: 1,
        human_edit_lines: 0,
        evals_passed: 40,
        evals_total: 40,
      },
      {
        external_key: "SCRUM-29",
        title: "Tune Qdrant search settings and sync docs",
        minutes: 52,
        cost_usd: "1.80",
        runs: 3,
        human_edit_lines: 12,
        evals_passed: 40,
        evals_total: 40,
      },
    ],
  },
  all: {
    ticket_to_pr_median_min: 41,
    agent_done_share: 0.80,
    human_edit_rate: 0.16,
    escaped_bugs_per_story: 0.10,
    cost_per_story_usd: "1.32",
    golden_eval_regressions: 0,
    per_story: [
      {
        external_key: "SCRUM-14",
        title: "Show only the sections the answer actually cites",
        minutes: 28,
        cost_usd: "0.42",
        runs: 1,
        human_edit_lines: 0,
        evals_passed: 40,
        evals_total: 40,
      },
    ],
  },
};

export class MockDatabase {
  users = { ...mockUsers };
  workItems = [...mockWorkItems];
  agents = [...mockAgents];
  runs = [...mockRuns];
  artifacts = [...mockArtifacts];
  approvals = [...mockApprovals];
  events = [...mockEvents];
  metrics = { ...mockMetrics };

  getCurrentUser(): User {
    return this.users.current;
  }

  setCurrentUserRole(role: User["role"]) {
    this.users.current.role = role;
  }

  getWorkItems(params?: { stage?: string; status?: string; epic?: string; q?: string }): WorkItem[] {
    let result = [...this.workItems];
    if (params?.stage) {
      result = result.filter((item) => item.stage === params.stage);
    }
    if (params?.status) {
      result = result.filter((item) => item.status === params.status);
    }
    if (params?.epic) {
      result = result.filter((item) => item.epic.toLowerCase().includes(params.epic!.toLowerCase()));
    }
    if (params?.q) {
      const q = params.q.toLowerCase();
      result = result.filter(
        (item) =>
          item.title.toLowerCase().includes(q) ||
          item.external_key.toLowerCase().includes(q) ||
          item.description.toLowerCase().includes(q)
      );
    }
    return result;
  }

  getWorkItemDetail(id: string) {
    const item = this.workItems.find((w) => w.id === id);
    if (!item) return null;

    const runs = this.runs.filter((r) => r.work_item_id === id);
    const artifacts = this.artifacts.filter((a) => a.work_item_id === id);
    const approvals = this.approvals.filter((ap) => ap.work_item_id === id);
    const events = this.events.filter((e) => e.work_item_id === id);

    return { item, runs, artifacts, approvals, events };
  }

  startRun(workItemId: string, stage: Stage): Run {
    const workItem = this.workItems.find((w) => w.id === workItemId);
    if (!workItem) {
      throw new Error(`Work item ${workItemId} not found`);
    }

    const agent = this.agents.find((a) => a.stage === stage && a.is_active) || this.agents[0];
    const attempts = this.runs.filter((r) => r.work_item_id === workItemId && r.stage === stage).length;
    const newRun: Run = {
      id: `e0100000-0000-0000-0000-${String(Date.now()).slice(-12)}`,
      work_item_id: workItemId,
      agent_id: agent.id,
      stage,
      attempt: attempts + 1,
      status: "running",
      model: agent.model,
      input_tokens: 1500,
      output_tokens: 350,
      cost_usd: "0.15",
      steps_used: 1,
      error: null,
      langfuse_trace_id: `trace_${stage}_${workItem.external_key.toLowerCase()}_${Date.now()}`,
      started_at: new Date().toISOString(),
      ended_at: null,
    };

    this.runs.push(newRun);

    workItem.stage = stage;
    workItem.status = "running";
    workItem.updated_at = new Date().toISOString();

    this.events.unshift({
      id: `b0100000-0000-0000-0000-${String(Date.now()).slice(-12)}`,
      work_item_id: workItemId,
      run_id: newRun.id,
      actor_type: "agent",
      actor_id: agent.id,
      action: "run.started",
      source: "adlc/orchestrator",
      payload: { stage, attempt: newRun.attempt },
      created_at: new Date().toISOString(),
    });

    return newRun;
  }

  createApproval(payload: {
    run_id: string;
    artifact_id?: string;
    gate: Gate;
    decision: Decision;
    comment?: string;
  }): Approval {
    const run = this.runs.find((r) => r.id === payload.run_id);
    if (!run) {
      throw new Error(`Run ${payload.run_id} not found`);
    }

    const workItem = this.workItems.find((w) => w.id === run.work_item_id);
    if (!workItem) {
      throw new Error(`Work item ${run.work_item_id} not found`);
    }

    const approval: Approval = {
      id: `c0100000-0000-0000-0000-${String(Date.now()).slice(-12)}`,
      work_item_id: workItem.id,
      run_id: payload.run_id,
      artifact_id: payload.artifact_id || null,
      gate: payload.gate,
      decision: payload.decision,
      comment: payload.comment || null,
      decided_by: this.users.current,
      decided_at: new Date().toISOString(),
    };

    this.approvals.push(approval);

    if (payload.decision === "approved") {
      if (payload.gate === "spec") {
        workItem.stage = "build";
        workItem.status = "queued";
      } else if (payload.gate === "merge") {
        workItem.stage = "release";
        workItem.status = "done";
      }
    } else if (payload.decision === "rejected") {
      workItem.status = "cancelled";
    } else if (payload.decision === "changes_requested") {
      workItem.status = "blocked";
    }
    workItem.updated_at = new Date().toISOString();

    this.events.unshift({
      id: `b0100000-0000-0000-0000-${String(Date.now()).slice(-12)}`,
      work_item_id: workItem.id,
      run_id: payload.run_id,
      actor_type: "user",
      actor_id: this.users.current.id,
      action: `gate.${payload.gate}.${payload.decision}`,
      source: "adlc/ui",
      payload: {
        gate: payload.gate,
        decision: payload.decision,
        comment: payload.comment || "",
      },
      created_at: new Date().toISOString(),
    });

    return approval;
  }

  syncJira(): { created: number; updated: number } {
    this.events.unshift({
      id: `b0100000-0000-0000-0000-${String(Date.now()).slice(-12)}`,
      work_item_id: null,
      run_id: null,
      actor_type: "system",
      actor_id: "jira-manual-sync",
      action: "jira.synced",
      source: "adlc/ui",
      payload: { manual: true, created: 1, updated: 3 },
      created_at: new Date().toISOString(),
    });
    return { created: 1, updated: 3 };
  }

  getAgents(): Agent[] {
    const map = new Map<string, Agent>();
    for (const a of this.agents) {
      const existing = map.get(a.name);
      if (!existing || a.version > existing.version) {
        map.set(a.name, a);
      }
    }
    return Array.from(map.values());
  }

  getAgentVersions(name: string): Agent[] {
    return this.agents
      .filter((a) => a.name.toLowerCase() === name.toLowerCase())
      .sort((a, b) => b.version - a.version);
  }

  createAgent(payload: {
    stage: Stage;
    name: string;
    model: string;
    system_prompt: string;
    allowed_tools: string[];
    max_steps: number;
    cost_limit_usd: string;
    is_active: boolean;
  }): Agent {
    const existing = this.agents.filter((a) => a.name.toLowerCase() === payload.name.toLowerCase());
    const nextVersion = existing.length > 0 ? Math.max(...existing.map((a) => a.version)) + 1 : 1;

    if (payload.is_active) {
      for (const a of existing) {
        a.is_active = false;
      }
    }

    const newAgent: Agent = {
      id: `f01a0000-0000-0000-0000-${String(Date.now()).slice(-12)}`,
      stage: payload.stage,
      name: payload.name,
      version: nextVersion,
      model: payload.model,
      system_prompt: payload.system_prompt,
      allowed_tools: payload.allowed_tools,
      max_steps: payload.max_steps,
      cost_limit_usd: payload.cost_limit_usd,
      is_active: payload.is_active,
      created_at: new Date().toISOString(),
    };

    this.agents.unshift(newAgent);

    this.events.unshift({
      id: `b0100000-0000-0000-0000-${String(Date.now()).slice(-12)}`,
      work_item_id: null,
      run_id: null,
      actor_type: "user",
      actor_id: this.users.current.id,
      action: "agent.version_created",
      source: "adlc/ui",
      payload: { name: newAgent.name, version: newAgent.version, model: newAgent.model },
      created_at: new Date().toISOString(),
    });

    return newAgent;
  }

  getMetrics(period: "sprint" | "30d" | "all" = "sprint"): MetricsResponse {
    return this.metrics[period] || this.metrics.sprint;
  }

  getEvents(params?: { actor_type?: string; q?: string; from?: string; to?: string }): Event[] {
    let result = [...this.events].sort(
      (a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
    );

    if (params?.actor_type && params.actor_type !== "all") {
      result = result.filter((e) => e.actor_type === params.actor_type);
    }
    if (params?.q) {
      const q = params.q.toLowerCase();
      result = result.filter(
        (e) =>
          e.action.toLowerCase().includes(q) ||
          e.source.toLowerCase().includes(q) ||
          e.actor_id.toLowerCase().includes(q)
      );
    }
    if (params?.from) {
      result = result.filter((e) => new Date(e.created_at) >= new Date(params.from!));
    }
    if (params?.to) {
      result = result.filter((e) => new Date(e.created_at) <= new Date(params.to!));
    }

    return result;
  }

  getEventsCsv(): string {
    const headers = ["id", "work_item_id", "actor_type", "actor_id", "action", "source", "created_at"];
    const rows = this.events.map((e) => [
      e.id,
      e.work_item_id || "",
      e.actor_type,
      e.actor_id,
      e.action,
      e.source,
      e.created_at,
    ]);
    return [headers.join(","), ...rows.map((r) => r.map((c) => `"${c}"`).join(","))].join("\n");
  }

  // --- Setup Wizard State & Methods ---
  setupConfig: SetupConfig = {
    jira: {
      url: "https://pocketcounsel.atlassian.net",
      email: "pravash@pocketcounsel.ai",
      api_token: "ATATT3xFfGF0exampletoken9876",
      project_key: "ADLC",
    },
    github: {
      repo_full_name: "pocketcounsel/ai-server",
      default_branch: "main",
      auth_method: "app",
      token_or_key: "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA...",
      app_id: "109842",
    },
    langfuse: {
      host: "https://cloud.langfuse.com",
      public_key: "pk-lf-98a72b14-0000-4000-a000-000000000001",
      secret_key: "sk-lf-01928374-0000-4000-a000-000000000002",
    },
    llm: {
      anthropic_api_key: "sk-ant-api03-abcdef1234567890",
      openai_api_key: "sk-proj-backup9876543210",
      default_model: "claude-3-5-sonnet-20241022",
      cost_limit_usd: "5.00",
    },
  };

  setupStatus: {
    jira_connected: boolean;
    github_connected: boolean;
    langfuse_connected: boolean;
    llm_configured: boolean;
    is_complete: boolean;
  } = {
    jira_connected: true,
    github_connected: true,
    langfuse_connected: true,
    llm_configured: true,
    is_complete: true,
  };

  getSetupStatus(): SetupStatus {
    return {
      ...this.setupStatus,
      intake_label: "ready-for-agent",
      config: this.setupConfig,
    };
  }

  testJira(config: JiraConfig): ConnectionTestResult {
    if (!config.url || !config.api_token || !config.project_key) {
      return { success: false, message: "Missing required Jira fields." };
    }
    return {
      success: true,
      message: `Successfully connected to Jira (${config.project_key})`,
      details: {
        statuses_found: ["ready-for-agent", "Spec review", "In progress", "Done"],
        permissions: ["read_issues", "update_status", "add_comments"],
      },
    };
  }

  testGithub(config: GithubConfig): ConnectionTestResult {
    if (!config.repo_full_name || !config.token_or_key) {
      return { success: false, message: "Missing repository or credentials." };
    }
    return {
      success: true,
      message: `Verified access to GitHub repository ${config.repo_full_name}`,
      details: {
        default_branch: config.default_branch || "main",
        permissions: ["contents:read", "contents:write", "pull_requests:write"],
      },
    };
  }

  testLangfuse(config: LangfuseConfig): ConnectionTestResult {
    if (!config.public_key || !config.secret_key) {
      return { success: false, message: "Missing Langfuse keys." };
    }
    return {
      success: true,
      message: `Ping trace sent successfully to ${config.host}`,
      details: { ingestion_latency_ms: 42, project_id: "lf_adlc_prod" },
    };
  }

  testLlm(config: LlmConfig): ConnectionTestResult {
    if (!config.anthropic_api_key) {
      return { success: false, message: "Anthropic API key required." };
    }
    return {
      success: true,
      message: `Model ${config.default_model} authenticated successfully (quota verified)`,
      details: { provider: "Anthropic", context_window: 200000 },
    };
  }

  saveSetupConfig(config: SetupConfig): SetupStatus {
    this.setupConfig = config;
    this.setupStatus = {
      jira_connected: Boolean(config.jira.api_token),
      github_connected: Boolean(config.github.token_or_key),
      langfuse_connected: Boolean(config.langfuse.secret_key),
      llm_configured: Boolean(config.llm.anthropic_api_key),
      is_complete: true,
    };
    return this.getSetupStatus();
  }

  getGoldenEvals(): GoldenEvalReport {
    return mockGoldenReport;
  }

  runGoldenEvals(): GoldenEvalReport {
    return mockGoldenReport;
  }
}

export const mockGoldenReport: GoldenEvalReport = {
  total_cases: 10,
  passed_cases: 10,
  failed_cases: 0,
  pass_rate_pct: 100.0,
  average_citation_score: 1.0,
  regressions_count: 0,
  is_passing: true,
  results: [
    {
      question_id: "GOLDEN-01",
      topic: "Inherent Quashing Jurisdiction",
      passed: true,
      citation_score: 1.0,
      principle_score: 1.0,
      has_forbidden_citation: false,
      missing_citations: [],
      matched_citations: ["BNSS 528", "Section 528"],
      matched_principles: ["inherent powers", "abuse of process", "ends of justice"],
      missing_principles: [],
      notes: "All statutory citations and principles validated.",
    },
    {
      question_id: "GOLDEN-02",
      topic: "Anticipatory Bail Application",
      passed: true,
      citation_score: 1.0,
      principle_score: 1.0,
      has_forbidden_citation: false,
      missing_citations: [],
      matched_citations: ["BNSS 482", "Section 482"],
      matched_principles: ["anticipatory bail", "apprehension of arrest"],
      missing_principles: [],
      notes: "All statutory citations and principles validated.",
    },
    {
      question_id: "GOLDEN-03",
      topic: "Police Custody and Remand Limits",
      passed: true,
      citation_score: 1.0,
      principle_score: 1.0,
      has_forbidden_citation: false,
      missing_citations: [],
      matched_citations: ["BNSS 187", "Section 187"],
      matched_principles: ["police custody", "remand", "default bail"],
      missing_principles: [],
      notes: "All statutory citations and principles validated.",
    },
    {
      question_id: "GOLDEN-04",
      topic: "Cheating and Property Delivery",
      passed: true,
      citation_score: 1.0,
      principle_score: 1.0,
      has_forbidden_citation: false,
      missing_citations: [],
      matched_citations: ["BNS 318", "Section 318"],
      matched_principles: ["cheating", "dishonestly inducing"],
      missing_principles: [],
      notes: "All statutory citations and principles validated.",
    },
    {
      question_id: "GOLDEN-05",
      topic: "Murder Definition and Punishment",
      passed: true,
      citation_score: 1.0,
      principle_score: 1.0,
      has_forbidden_citation: false,
      missing_citations: [],
      matched_citations: ["BNS 103", "Section 103"],
      matched_principles: ["murder", "death or imprisonment for life"],
      missing_principles: [],
      notes: "All statutory citations and principles validated.",
    },
    {
      question_id: "GOLDEN-06",
      topic: "Acts Endangering Sovereignty",
      passed: true,
      citation_score: 1.0,
      principle_score: 1.0,
      has_forbidden_citation: false,
      missing_citations: [],
      matched_citations: ["BNS 152", "Section 152"],
      matched_principles: ["sovereignty", "unity", "integrity of India"],
      missing_principles: [],
      notes: "All statutory citations and principles validated.",
    },
    {
      question_id: "GOLDEN-07",
      topic: "Zero FIR and Mandatory Registration",
      passed: true,
      citation_score: 1.0,
      principle_score: 1.0,
      has_forbidden_citation: false,
      missing_citations: [],
      matched_citations: ["BNSS 173", "Section 173"],
      matched_principles: ["zero fir", "cognizable offence"],
      missing_principles: [],
      notes: "All statutory citations and principles validated.",
    },
    {
      question_id: "GOLDEN-08",
      topic: "Maintenance of Wife, Children, and Parents",
      passed: true,
      citation_score: 1.0,
      principle_score: 1.0,
      has_forbidden_citation: false,
      missing_citations: [],
      matched_citations: ["BNSS 144", "Section 144"],
      matched_principles: ["maintenance", "monthly allowance"],
      missing_principles: [],
      notes: "All statutory citations and principles validated.",
    },
    {
      question_id: "GOLDEN-09",
      topic: "Electronic Evidence Admissibility",
      passed: true,
      citation_score: 1.0,
      principle_score: 1.0,
      has_forbidden_citation: false,
      missing_citations: [],
      matched_citations: ["BSA 63", "Section 63"],
      matched_principles: ["electronic record", "certificate", "hash value"],
      missing_principles: [],
      notes: "All statutory citations and principles validated.",
    },
    {
      question_id: "GOLDEN-10",
      topic: "Speedy Legal Aid and Right to Counsel",
      passed: true,
      citation_score: 1.0,
      principle_score: 1.0,
      has_forbidden_citation: false,
      missing_citations: [],
      matched_citations: ["BNSS 379", "Section 379"],
      matched_principles: ["legal aid", "counsel", "article 21"],
      missing_principles: [],
      notes: "All statutory citations and principles validated.",
    },
  ],
  markdown_report:
    "# Golden Legal QA Evaluation Report: ✅ PASSED\n\n- **Benchmark Pass Rate**: 10/10 (100.0%)\n- **Citation Accuracy**: 100.0%\n- **Regressions Detected**: 0",
};

export const db = new MockDatabase();
