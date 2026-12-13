import { http, HttpResponse } from "msw";
import { db } from "./db";
import {
  StartRunPayloadSchema,
  CreateAgentPayloadSchema,
  JiraConfigSchema,
  GithubConfigSchema,
  LangfuseConfigSchema,
  LlmConfigSchema,
  SetupConfigSchema,
} from "@/lib/api/schemas";

const BASE_URL = process.env.NEXT_PUBLIC_API_URL || "/api/v1";

export const handlers = [
  // GET /me → User
  http.get(`${BASE_URL}/me`, () => {
    return HttpResponse.json(db.getCurrentUser());
  }),

  // GET /work-items?stage=&status=&epic=&q= → WorkItem[]
  http.get(`${BASE_URL}/work-items`, ({ request }) => {
    const url = new URL(request.url);
    const stage = url.searchParams.get("stage") || undefined;
    const status = url.searchParams.get("status") || undefined;
    const epic = url.searchParams.get("epic") || undefined;
    const q = url.searchParams.get("q") || undefined;

    const items = db.getWorkItems({ stage, status, epic, q });
    return HttpResponse.json(items);
  }),

  // GET /work-items/{id} → WorkItemDetail
  http.get(`${BASE_URL}/work-items/:id`, ({ params }) => {
    const { id } = params;
    const detail = db.getWorkItemDetail(id as string);
    if (!detail) {
      return HttpResponse.json({ detail: `Work item ${id} not found` }, { status: 404 });
    }
    return HttpResponse.json(detail);
  }),

  // POST /work-items/{id}/runs body { stage } → Run
  http.post(`${BASE_URL}/work-items/:id/runs`, async ({ params, request }) => {
    const { id } = params;
    try {
      const body = await request.json();
      const parsed = StartRunPayloadSchema.safeParse(body);
      if (!parsed.success) {
        return HttpResponse.json({ detail: "Invalid request body: stage is required" }, { status: 400 });
      }

      const run = db.startRun(id as string, parsed.data.stage);
      return HttpResponse.json(run, { status: 201 });
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : "Error starting run";
      return HttpResponse.json({ detail: message }, { status: 404 });
    }
  }),

  // POST /approvals body { run_id, artifact_id?, gate, decision, comment? } → Approval
  // (comment is required when decision is rejected or changes_requested; return 422 otherwise)
  http.post(`${BASE_URL}/approvals`, async ({ request }) => {
    try {
      const body = (await request.json()) as {
        run_id?: string;
        artifact_id?: string;
        gate?: string;
        decision?: string;
        comment?: string;
      };

      if (!body.run_id || !body.gate || !body.decision) {
        return HttpResponse.json({ detail: "Missing required fields" }, { status: 400 });
      }

      if (
        (body.decision === "rejected" || body.decision === "changes_requested") &&
        (!body.comment || body.comment.trim() === "")
      ) {
        return HttpResponse.json(
          { detail: "Comment is required when decision is rejected or changes_requested" },
          { status: 422 }
        );
      }

      const approval = db.createApproval({
        run_id: body.run_id,
        artifact_id: body.artifact_id,
        gate: body.gate as any,
        decision: body.decision as any,
        comment: body.comment,
      });

      return HttpResponse.json(approval, { status: 201 });
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : "Failed to record approval";
      return HttpResponse.json({ detail: message }, { status: 400 });
    }
  }),

  // POST /sync/jira → { created: number, updated: number }
  http.post(`${BASE_URL}/sync/jira`, () => {
    const result = db.syncJira();
    return HttpResponse.json(result);
  }),

  // GET /skills-and-tools → the plan, tools and skills for one service (sample data)
  http.get(`${BASE_URL}/skills-and-tools`, () => {
    return HttpResponse.json({
      services: ["mobile-app"],
      service: "mobile-app",
      plan: [
        { n: "1", name: "Pick up the ticket", detail: "SCRUM tickets in “ready-for-agent”", tag: "Jira" },
        { n: "2", name: "Gate 1: approve the analysis", detail: "A person decides", tag: "Gate" },
      ],
      connections: [
        { name: "Jira (mcp)", used_for: "Tickets, comments, labels and status", access: "Read + write", status: "Configured" },
      ],
      skills: [],
    });
  }),

  // GET /agents → Agent[]
  http.get(`${BASE_URL}/agents`, () => {
    return HttpResponse.json(db.getAgents());
  }),

  // GET /agents/{name}/versions → Agent[]
  http.get(`${BASE_URL}/agents/:name/versions`, ({ params }) => {
    const { name } = params;
    const versions = db.getAgentVersions(decodeURIComponent(name as string));
    return HttpResponse.json(versions);
  }),

  // POST /agents body (Agent fields without id/version) → Agent (always creates a new version)
  http.post(`${BASE_URL}/agents`, async ({ request }) => {
    try {
      const body = await request.json();
      const parsed = CreateAgentPayloadSchema.safeParse(body);
      if (!parsed.success) {
        return HttpResponse.json(
          { detail: `Validation error: ${parsed.error.errors.map((e) => e.message).join(", ")}` },
          { status: 400 }
        );
      }

      const agent = db.createAgent(parsed.data);
      return HttpResponse.json(agent, { status: 201 });
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : "Failed to create agent version";
      return HttpResponse.json({ detail: message }, { status: 400 });
    }
  }),

  // GET /metrics?period=sprint|30d|all → MetricsResponse
  http.get(`${BASE_URL}/metrics`, ({ request }) => {
    const url = new URL(request.url);
    const period = (url.searchParams.get("period") as "sprint" | "30d" | "all") || "sprint";
    return HttpResponse.json(db.getMetrics(period));
  }),

  // GET /events?actor_type=&q=&from=&to= → Event[]
  http.get(`${BASE_URL}/events`, ({ request }) => {
    const url = new URL(request.url);
    const actor_type = url.searchParams.get("actor_type") || undefined;
    const q = url.searchParams.get("q") || undefined;
    const from = url.searchParams.get("from") || undefined;
    const to = url.searchParams.get("to") || undefined;

    return HttpResponse.json(db.getEvents({ actor_type, q, from, to }));
  }),

  // GET /events/export.csv → CSV file
  http.get(`${BASE_URL}/events/export.csv`, () => {
    const csvData = db.getEventsCsv();
    return new HttpResponse(csvData, {
      status: 200,
      headers: {
        "Content-Type": "text/csv; charset=utf-8",
        "Content-Disposition": 'attachment; filename="adlc-events-export.csv"',
      },
    });
  }),

  // GET /runs/{id}/stream → Server-Sent Events, each event { time, level, message }
  http.get(`${BASE_URL}/runs/:id/stream`, ({ params }) => {
    const { id } = params;
    const encoder = new TextEncoder();

    const stream = new ReadableStream({
      start(controller) {
        const sampleLogs = [
          { level: "info", message: `[ADLC] Connecting to agent run ${id}...` },
          { level: "info", message: "Fetching statutory embeddings from Qdrant..." },
          { level: "debug", message: "Retrieved 4 chunks for BNSS Section 528 (inherent powers)" },
          { level: "info", message: "Running hypothesis ranking against Sentry error log..." },
          { level: "warn", message: "Detected optional field 'state' is None in request payload" },
          { level: "info", message: "Synthesizing fix in coverage/check.py on branch adlc/fix..." },
          { level: "info", message: "Executing repro pytest test_answer_no_state.py: PASSED" },
        ];

        sampleLogs.forEach((log, index) => {
          setTimeout(() => {
            const eventPayload = {
              time: new Date(Date.now() + index * 500).toISOString(),
              level: log.level,
              message: log.message,
            };
            const sseChunk = `data: ${JSON.stringify(eventPayload)}\n\n`;
            try {
              controller.enqueue(encoder.encode(sseChunk));
            } catch {
              // stream closed
            }
          }, index * 200);
        });

        setTimeout(() => {
          try {
            controller.close();
          } catch {
            // ignore
          }
        }, sampleLogs.length * 200 + 300);
      },
    });

    return new HttpResponse(stream, {
      headers: {
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-cache",
        Connection: "keep-alive",
      },
    });
  }),

  // --- Setup Wizard Endpoints ---
  http.get(`${BASE_URL}/learning`, () => {
    return HttpResponse.json({ decisions: 0, gates: [], first_try_rate: null, reasons: [], themes: [], unmatched: 0 });
  }),

  http.get(`${BASE_URL}/auth/status`, () => {
    return HttpResponse.json({ mode: "off", signed_in: true });
  }),

  http.get(`${BASE_URL}/projects`, () => {
    return HttpResponse.json([
      { name: "mobile-app", repo: "your-org/your-mobile-app", ships_as: "OTA update to Staging (ota/1.0.6)", setup_problem: null, tickets: 3, waiting_for_you: 1, running: 1, done: 1, spent_usd: "0.42" },
      { name: "trinet-assistant", repo: "your-org/trinet-assistant", ships_as: "Merge into main", setup_problem: "The repo in adlc.yaml is still a placeholder", tickets: 0, waiting_for_you: 0, running: 0, done: 0, spent_usd: "0.00" },
    ]);
  }),

  http.get(`${BASE_URL}/health`, () => {
    return HttpResponse.json({
      ok: true,
      checked_at: new Date().toISOString(),
      checks: [
        { name: "Runner", ok: true, detail: "adlc serve is running and picking up work" },
        { name: "Docker", ok: true, detail: "Docker answers, so fixes can run in a sandbox" },
        { name: "Day budget", ok: true, detail: "Spend today is under the day cap" },
        { name: "Leftover sandboxes", ok: true, detail: "No old sandbox boxes are left over" },
        { name: "Stuck tickets", ok: true, detail: "Every running ticket is making progress" },
      ],
    });
  }),

  http.get(`${BASE_URL}/setup/status`, () => {
    return HttpResponse.json(db.getSetupStatus());
  }),

  http.post(`${BASE_URL}/setup/test-jira`, async ({ request }) => {
    try {
      const body = await request.json();
      const parsed = JiraConfigSchema.safeParse(body);
      if (!parsed.success) {
        return HttpResponse.json(
          { success: false, message: parsed.error.errors.map((e) => e.message).join(", ") },
          { status: 400 }
        );
      }
      const res = db.testJira(parsed.data);
      return HttpResponse.json(res);
    } catch {
      return HttpResponse.json({ success: false, message: "Invalid request payload." }, { status: 400 });
    }
  }),

  http.post(`${BASE_URL}/setup/test-github`, async ({ request }) => {
    try {
      const body = await request.json();
      const parsed = GithubConfigSchema.safeParse(body);
      if (!parsed.success) {
        return HttpResponse.json(
          { success: false, message: parsed.error.errors.map((e) => e.message).join(", ") },
          { status: 400 }
        );
      }
      const res = db.testGithub(parsed.data);
      return HttpResponse.json(res);
    } catch {
      return HttpResponse.json({ success: false, message: "Invalid request payload." }, { status: 400 });
    }
  }),

  http.post(`${BASE_URL}/setup/test-langfuse`, async ({ request }) => {
    try {
      const body = await request.json();
      const parsed = LangfuseConfigSchema.safeParse(body);
      if (!parsed.success) {
        return HttpResponse.json(
          { success: false, message: parsed.error.errors.map((e) => e.message).join(", ") },
          { status: 400 }
        );
      }
      const res = db.testLangfuse(parsed.data);
      return HttpResponse.json(res);
    } catch {
      return HttpResponse.json({ success: false, message: "Invalid request payload." }, { status: 400 });
    }
  }),

  http.post(`${BASE_URL}/setup/test-llm`, async ({ request }) => {
    try {
      const body = await request.json();
      const parsed = LlmConfigSchema.safeParse(body);
      if (!parsed.success) {
        return HttpResponse.json(
          { success: false, message: parsed.error.errors.map((e) => e.message).join(", ") },
          { status: 400 }
        );
      }
      const res = db.testLlm(parsed.data);
      return HttpResponse.json(res);
    } catch {
      return HttpResponse.json({ success: false, message: "Invalid request payload." }, { status: 400 });
    }
  }),

  http.post(`${BASE_URL}/setup/save`, async ({ request }) => {
    try {
      const body = await request.json();
      const parsed = SetupConfigSchema.safeParse(body);
      if (!parsed.success) {
        return HttpResponse.json(
          { detail: parsed.error.errors.map((e) => e.message).join(", ") },
          { status: 400 }
        );
      }
      const updatedStatus = db.saveSetupConfig(parsed.data);
      return HttpResponse.json(updatedStatus);
    } catch {
      return HttpResponse.json({ detail: "Failed to save configuration." }, { status: 400 });
    }
  }),

  // --- Golden Evals ---
  http.get(`${BASE_URL}/evals/golden`, () => {
    return HttpResponse.json(db.getGoldenEvals());
  }),

  http.post(`${BASE_URL}/evals/golden/run`, () => {
    return HttpResponse.json(db.runGoldenEvals());
  }),
];
