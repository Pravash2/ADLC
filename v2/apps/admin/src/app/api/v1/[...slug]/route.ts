import { NextRequest, NextResponse } from "next/server";
import { db } from "@/mocks/db";
import {
  StartRunPayloadSchema,
  JiraConfigSchema,
  GithubConfigSchema,
  LangfuseConfigSchema,
  LlmConfigSchema,
  SetupConfigSchema,
} from "@/lib/api/schemas";

export async function GET(
  request: NextRequest,
  { params }: { params: { slug: string[] } }
) {
  const slug = params.slug.join("/");
  const { searchParams } = new URL(request.url);

  if (slug === "me") {
    return NextResponse.json(db.getCurrentUser());
  }

  if (slug === "work-items") {
    const stage = searchParams.get("stage") || undefined;
    const status = searchParams.get("status") || undefined;
    const epic = searchParams.get("epic") || undefined;
    const q = searchParams.get("q") || undefined;
    return NextResponse.json(db.getWorkItems({ stage, status, epic, q }));
  }

  if (slug.startsWith("work-items/")) {
    const parts = slug.split("/");
    const id = parts[1];
    const detail = db.getWorkItemDetail(id);
    if (!detail) {
      return NextResponse.json({ detail: `Work item ${id} not found` }, { status: 404 });
    }
    return NextResponse.json(detail);
  }

  if (slug === "agents") {
    return NextResponse.json(db.getAgents());
  }

  if (slug.startsWith("agents/") && slug.endsWith("/versions")) {
    const name = slug.split("/")[1];
    return NextResponse.json(db.getAgentVersions(name));
  }

  if (slug === "metrics") {
    const period = (searchParams.get("period") as "sprint" | "30d" | "all") || "sprint";
    return NextResponse.json(db.getMetrics(period));
  }

  if (slug === "events") {
    const actor_type = searchParams.get("actor_type") || undefined;
    const q = searchParams.get("q") || undefined;
    const from = searchParams.get("from") || undefined;
    const to = searchParams.get("to") || undefined;
    return NextResponse.json(db.getEvents({ actor_type, q, from, to }));
  }

  if (slug === "events/export") {
    return new NextResponse(db.getEventsCsv(), {
      headers: {
        "Content-Type": "text/csv",
        "Content-Disposition": 'attachment; filename="adlc-audit-events.csv"',
      },
    });
  }

  if (slug === "setup/status") {
    return NextResponse.json(db.getSetupStatus());
  }

  if (slug === "evals/golden") {
    return NextResponse.json(db.getGoldenEvals());
  }

  return NextResponse.json({ detail: `Not found: ${slug}` }, { status: 404 });
}

export async function POST(
  request: NextRequest,
  { params }: { params: { slug: string[] } }
) {
  const slug = params.slug.join("/");

  if (slug === "work-items/sync-jira") {
    const res = db.syncJira();
    return NextResponse.json({ success: true, ...res });
  }

  if (slug.startsWith("work-items/") && slug.endsWith("/runs")) {
    const id = slug.split("/")[1];
    const body = await request.json();
    const parsed = StartRunPayloadSchema.safeParse(body);
    if (!parsed.success) {
      return NextResponse.json({ detail: "Invalid request body" }, { status: 400 });
    }
    const run = db.startRun(id, parsed.data.stage);
    return NextResponse.json(run, { status: 201 });
  }

  if (slug.startsWith("work-items/") && slug.endsWith("/approvals")) {
    const id = slug.split("/")[1];
    const body = await request.json();
    const approval = db.createApproval({
      run_id: body.run_id,
      artifact_id: body.artifact_id,
      gate: body.gate,
      decision: body.decision,
      comment: body.comment,
    });
    return NextResponse.json(approval, { status: 201 });
  }

  if (slug === "setup/test-jira") {
    const body = await request.json();
    const parsed = JiraConfigSchema.safeParse(body);
    if (!parsed.success) return NextResponse.json({ success: false }, { status: 400 });
    return NextResponse.json(db.testJira(parsed.data));
  }

  if (slug === "setup/test-github") {
    const body = await request.json();
    const parsed = GithubConfigSchema.safeParse(body);
    if (!parsed.success) return NextResponse.json({ success: false }, { status: 400 });
    return NextResponse.json(db.testGithub(parsed.data));
  }

  if (slug === "setup/test-langfuse") {
    const body = await request.json();
    const parsed = LangfuseConfigSchema.safeParse(body);
    if (!parsed.success) return NextResponse.json({ success: false }, { status: 400 });
    return NextResponse.json(db.testLangfuse(parsed.data));
  }

  if (slug === "setup/test-llm") {
    const body = await request.json();
    const parsed = LlmConfigSchema.safeParse(body);
    if (!parsed.success) return NextResponse.json({ success: false }, { status: 400 });
    return NextResponse.json(db.testLlm(parsed.data));
  }

  if (slug === "setup/save") {
    const body = await request.json();
    const parsed = SetupConfigSchema.safeParse(body);
    if (!parsed.success) return NextResponse.json({ detail: "Invalid config" }, { status: 400 });
    return NextResponse.json(db.saveSetupConfig(parsed.data));
  }

  if (slug === "evals/golden/run") {
    return NextResponse.json(db.runGoldenEvals());
  }

  return NextResponse.json({ detail: `Not found: ${slug}` }, { status: 404 });
}
