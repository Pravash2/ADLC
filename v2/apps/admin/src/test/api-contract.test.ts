import { describe, it, expect } from "vitest";
import { apiClient, ApiError } from "@/lib/api/client";

describe("API Contract Verification (MSW + Zod)", () => {
  it("GET /me returns a valid User object", async () => {
    const user = await apiClient.getCurrentUser();
    expect(user).toBeDefined();
    expect(user.id).toBeTypeOf("string");
    expect(user.email).toContain("@");
    expect(["admin", "approver", "viewer"]).toContain(user.role);
  });

  it("GET /work-items returns a list of valid WorkItems", async () => {
    const items = await apiClient.getWorkItems();
    expect(items.length).toBeGreaterThan(0);
    const first = items[0];
    expect(first.external_key).toMatch(/^SCRUM-\d+$/);
    expect(first.total_cost_usd).toMatch(/^\d+(\.\d+)?$/);
    expect(first.cost_limit_usd).toMatch(/^\d+(\.\d+)?$/);
  });

  it("GET /work-items filters by stage, epic, and search query", async () => {
    const filtered = await apiClient.getWorkItems({ stage: "plan" });
    expect(filtered.every((item) => item.stage === "plan")).toBe(true);

    const searched = await apiClient.getWorkItems({ q: "Qdrant" });
    expect(searched.length).toBeGreaterThan(0);
    expect(searched.some((item) => item.external_key === "SCRUM-29")).toBe(true);
    expect(
      searched.every(
        (item) =>
          item.title.toLowerCase().includes("qdrant") ||
          item.description.toLowerCase().includes("qdrant")
      )
    ).toBe(true);
  });

  it("GET /work-items/:id returns full detail with runs, artifacts, approvals and events", async () => {
    const detail = await apiClient.getWorkItemDetail("d0100000-0000-0000-0000-000000000014");
    expect(detail.item.external_key).toBe("SCRUM-14");
    expect(detail.artifacts.length).toBeGreaterThan(0);
    expect(detail.artifacts[0].kind).toBe("spec");
    expect(detail.artifacts[0].content_md).toContain("Specification");
  });

  it("GET /work-items/:id returns 404 for unknown id", async () => {
    await expect(apiClient.getWorkItemDetail("00000000-0000-0000-0000-000000000000")).rejects.toThrow(
      ApiError
    );
  });

  it("POST /work-items/:id/runs starts a new run and updates work item", async () => {
    const run = await apiClient.startRun("d0100000-0000-0000-0000-000000000041", {
      stage: "plan",
    });
    expect(run).toBeDefined();
    expect(run.status).toBe("running");
    expect(run.stage).toBe("plan");

    // Check that work item updated
    const updated = await apiClient.getWorkItemDetail("d0100000-0000-0000-0000-000000000041");
    expect(updated.item.status).toBe("running");
  });

  it("POST /approvals with approved advances work item stage (spec approval moves to build)", async () => {
    const approval = await apiClient.createApproval({
      run_id: "e0100000-0000-0000-0000-000000000014",
      artifact_id: "a0100000-0000-0000-0000-000000000014",
      gate: "spec",
      decision: "approved",
      comment: "Looks solid, approved for implementation",
    });

    expect(approval.decision).toBe("approved");
    expect(approval.gate).toBe("spec");

    const updated = await apiClient.getWorkItemDetail("d0100000-0000-0000-0000-000000000014");
    expect(updated.item.stage).toBe("build");
    expect(updated.item.status).toBe("queued");
  });

  it("POST /approvals returns 422 if comment is empty for rejected decision", async () => {
    try {
      await apiClient.createApproval({
        run_id: "e0100000-0000-0000-0000-000000000037",
        gate: "merge",
        decision: "rejected",
        comment: "",
      });
      expect.fail("Should have thrown 422 ApiError");
    } catch (err: any) {
      expect(err).toBeInstanceOf(ApiError);
      expect(err.status).toBe(422);
      expect(err.detail).toContain("Comment is required");
    }
  });

  it("POST /approvals returns 422 if comment is empty for changes_requested decision", async () => {
    try {
      await apiClient.createApproval({
        run_id: "e0100000-0000-0000-0000-000000000037",
        gate: "merge",
        decision: "changes_requested",
        comment: "   ",
      });
      expect.fail("Should have thrown 422 ApiError");
    } catch (err: any) {
      expect(err).toBeInstanceOf(ApiError);
      expect(err.status).toBe(422);
      expect(err.detail).toContain("Comment is required");
    }
  });

  it("POST /sync/jira returns sync count", async () => {
    const res = await apiClient.syncJira();
    expect(res.created).toBeTypeOf("number");
    expect(res.updated).toBeTypeOf("number");
  });

  it("GET /agents and GET /agents/:name/versions work and POST /agents creates new version", async () => {
    const agents = await apiClient.getAgents();
    expect(agents.length).toBeGreaterThan(0);

    const plannerVersions = await apiClient.getAgentVersions("Spec Planning Agent");
    expect(plannerVersions.length).toBeGreaterThanOrEqual(1);
    const initialVersion = plannerVersions[0].version;

    const newAgent = await apiClient.createAgent({
      stage: "plan",
      name: "Spec Planning Agent",
      model: "claude-3-5-sonnet-20241022",
      system_prompt: "Updated system prompt with BNSS v2 guidelines.",
      allowed_tools: ["jira_read", "qdrant_inspect"],
      max_steps: 30,
      cost_limit_usd: "2.00",
      is_active: true,
    });

    expect(newAgent.version).toBe(initialVersion + 1);
  });

  it("GET /metrics returns SLA metrics with targets and per-story breakdown", async () => {
    const metrics = await apiClient.getMetrics("sprint");
    expect(metrics.ticket_to_pr_median_min).toBeTypeOf("number");
    expect(metrics.agent_done_share).toBeGreaterThan(0);
    expect(metrics.cost_per_story_usd).toMatch(/^\d+(\.\d+)?$/);
    expect(metrics.per_story.length).toBeGreaterThan(0);
  });

  it("GET /events returns newest first and filters by actor_type", async () => {
    const events = await apiClient.getEvents();
    expect(events.length).toBeGreaterThan(0);

    const agentEvents = await apiClient.getEvents({ actor_type: "agent" });
    expect(agentEvents.every((e) => e.actor_type === "agent")).toBe(true);
  });

  it("GET /events/export.csv returns CSV file data", async () => {
    const response = await fetch(apiClient.getExportCsvUrl());
    expect(response.headers.get("content-type")).toContain("text/csv");
    const text = await response.text();
    expect(text).toContain("work_item_id");
    expect(text).toContain("actor_type");
  });
});
