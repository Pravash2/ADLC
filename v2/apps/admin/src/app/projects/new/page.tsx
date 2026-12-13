"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { Header } from "@/components/layout/Header";
import { Button } from "@/components/common/Button";
import { apiClient } from "@/lib/api/client";
import type { NewProject, RepoScan } from "@/lib/api/schemas";
import { useProject } from "@/lib/project";

const words = (text: string) => text.split(/[\s,]+/).filter(Boolean);
const field =
  "min-h-[38px] px-3 border border-border rounded-control bg-background text-body text-sm font-mono focus-visible:outline-2 focus-visible:outline-accent";

function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1 text-xs font-medium text-body">
      {label}
      {children}
      {hint && <span className="font-normal text-muted">{hint}</span>}
    </label>
  );
}

// Three steps: the repo, where its errors come from, how it is checked. Then review and add.
export default function AddProjectPage() {
  const [form, setForm] = useState({
    name: "",
    repo: "",
    repo_path: "",
    language: "python" as NewProject["language"],
    target_branch: "main",
    error_kind: "sentry" as NewProject["error_kind"],
    error_project: "",
    sandbox_image: "",
    test_command: "",
    lint_command: "",
    typecheck_command: "",
    approvers: "",
    accept_reports: false,
  });
  const [problems, setProblems] = useState<string[]>([]);
  const [scan, setScan] = useState<RepoScan | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const router = useRouter();
  const queryClient = useQueryClient();
  const { setProject } = useProject();

  const set = (key: keyof typeof form, value: string | boolean) => {
    setForm((f) => ({ ...f, [key]: value }));
    setReady(false);
  };
  const body = (): NewProject => ({
    ...form,
    test_command: words(form.test_command),
    lint_command: words(form.lint_command),
    typecheck_command: words(form.typecheck_command),
    approvers: form.approvers.split(",").map((a) => a.trim()).filter(Boolean),
    ...(scan ? { skills: picked } : {}),
  });

  // Read the clone: the branch it ships from and the skills it implies. Nothing is saved yet.
  const scanRepo = async () => {
    setBusy(true);
    try {
      const found = await apiClient.scanRepo(form.repo_path);
      setScan(found);
      setPicked(found.skills.map((s) => s.name));
      setForm((f) => ({ ...f, target_branch: found.target_branch }));
      setReady(false);
      setProblems([]);
    } catch (err) {
      setProblems([(err as { detail?: string }).detail ?? (err as Error).message]);
    } finally {
      setBusy(false);
    }
  };
  const toggle = (name: string) =>
    setPicked((p) => (p.includes(name) ? p.filter((n) => n !== name) : [...p, name]));

  const check = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const result = await apiClient.checkProject(body());
      setProblems(result.problems);
      setReady(result.problems.length === 0);
    } catch (err) {
      setProblems([(err as { detail?: string }).detail ?? (err as Error).message]);
    } finally {
      setBusy(false);
    }
  };

  const add = async () => {
    setBusy(true);
    try {
      const made = await apiClient.addProject(body());
      await queryClient.invalidateQueries();
      setProject(made.name);
      router.push("/projects");
    } catch (err) {
      setProblems([(err as { detail?: string }).detail ?? (err as Error).message]);
      setReady(false);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex flex-col gap-6 max-w-3xl w-full mx-auto pb-16">
      <Header title="Add a project" subtitle="One repo ADLC may fix. It is written to v2/config/adlc.yaml." />

      <form onSubmit={check} className="flex flex-col gap-5" aria-label="New project">
        <section className="bg-surface border border-border rounded-card p-5 grid grid-cols-1 sm:grid-cols-2 gap-4" aria-label="1. The repo">
          <h2 className="sm:col-span-2 font-heading font-semibold text-base">1. The repo</h2>
          <Field label="Name" hint="Lowercase and dashes, like billing-api">
            <input className={field} required value={form.name} onChange={(e) => set("name", e.target.value)} />
          </Field>
          <Field label="GitHub repo" hint="owner/name">
            <input className={field} required value={form.repo} onChange={(e) => set("repo", e.target.value)} />
          </Field>
          <Field label="Local clone" hint="A folder on this machine, like ~/work/billing-api">
            <input className={field} required value={form.repo_path} onChange={(e) => set("repo_path", e.target.value)} />
          </Field>
          <Field label="Target branch" hint={scan ? `From the scan: ${scan.branch_reason}` : "Fixes merge here. Scan the repo to work it out"}>
            <input className={field} required value={form.target_branch} onChange={(e) => set("target_branch", e.target.value)} />
          </Field>
          <div className="sm:col-span-2 flex items-center gap-3">
            <Button type="button" variant="secondary" disabled={busy || !form.repo_path} onClick={scanRepo}>
              Scan repo
            </Button>
            <span className="text-xs text-muted">Reads the clone to choose the branch and draft the skills. Nothing is saved yet.</span>
          </div>
        </section>

        {scan && (
          <section className="bg-surface border border-border rounded-card p-5 flex flex-col gap-3" aria-label="Skills">
            <h2 className="font-heading font-semibold text-base">Skills the fix agent will follow</h2>
            <p className="text-xs text-muted">
              Drafted from the repo and saved to skills/{form.name || "<name>"}/. Untick any you do not want. You can edit them later;
              a skill you edit is never overwritten by a new scan.
            </p>
            {scan.skills.length === 0 && <p className="text-sm text-muted">The scan found nothing to write a skill about.</p>}
            {scan.skills.map((s) => (
              <details key={s.name} className="border border-border rounded-control p-3">
                <summary className="flex items-center gap-2 cursor-pointer text-sm">
                  <input
                    type="checkbox"
                    aria-label={`Keep ${s.name}`}
                    checked={picked.includes(s.name)}
                    onChange={() => toggle(s.name)}
                    onClick={(e) => e.stopPropagation()}
                  />
                  <span className="font-mono">{s.name}</span>
                  <span className="text-xs text-muted truncate">from {s.detected_from.join(", ")}</span>
                </summary>
                <pre className="mt-2 text-xs whitespace-pre-wrap font-mono text-body">{s.body}</pre>
              </details>
            ))}
          </section>
        )}

        <section className="bg-surface border border-border rounded-card p-5 grid grid-cols-1 sm:grid-cols-2 gap-4" aria-label="2. Where errors come from">
          <h2 className="sm:col-span-2 font-heading font-semibold text-base">2. Where errors come from</h2>
          <Field label="Error source">
            <select className={field} value={form.error_kind} onChange={(e) => set("error_kind", e.target.value)}>
              <option value="sentry">Sentry (apps)</option>
              <option value="elastic">Elasticsearch logs (services)</option>
            </select>
          </Field>
          <Field label="Project name there" hint="As it is called in Sentry or the log index">
            <input className={field} required value={form.error_project} onChange={(e) => set("error_project", e.target.value)} />
          </Field>
          <label className="sm:col-span-2 flex items-center gap-2 text-xs">
            <input type="checkbox" checked={form.accept_reports} onChange={(e) => set("accept_reports", e.target.checked)} />
            Also work on bugs people report, with no error in the error source
          </label>
        </section>

        <section className="bg-surface border border-border rounded-card p-5 grid grid-cols-1 sm:grid-cols-2 gap-4" aria-label="3. How it is checked">
          <h2 className="sm:col-span-2 font-heading font-semibold text-base">3. How a fix is checked</h2>
          <Field label="Language">
            <select className={field} value={form.language} onChange={(e) => set("language", e.target.value)}>
              <option value="python">Python</option>
              <option value="node">Node / TypeScript</option>
            </select>
          </Field>
          {form.language === "node" ? (
            <Field label="Sandbox image" hint="Run scripts/build_node_sandbox.sh <clone> <name> and paste the sha256 it prints">
              <input className={field} value={form.sandbox_image} onChange={(e) => set("sandbox_image", e.target.value)} />
            </Field>
          ) : (
            <div />
          )}
          <Field label="Test command" hint="Empty: the usual one for the language">
            <input className={field} value={form.test_command} onChange={(e) => set("test_command", e.target.value)} />
          </Field>
          <Field label="Lint command" hint="Empty: the usual one">
            <input className={field} value={form.lint_command} onChange={(e) => set("lint_command", e.target.value)} />
          </Field>
          <Field label="Typecheck command" hint="Empty: the usual one">
            <input className={field} value={form.typecheck_command} onChange={(e) => set("typecheck_command", e.target.value)} />
          </Field>
          <Field label="Approvers" hint="Names or emails that may decide at a gate, separated by commas. Empty: the global list">
            <input className={field} value={form.approvers} onChange={(e) => set("approvers", e.target.value)} />
          </Field>
        </section>

        {problems.length > 0 && (
          <ul role="alert" className="bg-danger-soft border border-danger/20 text-danger rounded-card p-4 text-sm list-disc pl-8">
            {problems.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        )}
        {ready && (
          <p role="status" className="bg-success-soft border border-success/20 text-success-text rounded-card p-4 text-sm">
            Looks good. Adding it writes a new block to adlc.yaml; restart <code className="font-mono">adlc serve</code> so the runner picks it up.
          </p>
        )}

        <div className="flex gap-2 justify-end">
          <Link href="/projects" className="text-sm text-muted self-center mr-auto">
            Cancel
          </Link>
          <Button type="submit" variant="secondary" disabled={busy}>
            Check
          </Button>
          <Button type="button" variant="primary" disabled={!ready || busy} onClick={add}>
            Add project
          </Button>
        </div>
      </form>
    </div>
  );
}
