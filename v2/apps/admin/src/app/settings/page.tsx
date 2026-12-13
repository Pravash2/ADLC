"use client";

import React, { useEffect, useMemo, useState } from "react";
import { Header } from "@/components/layout/Header";
import { Button } from "@/components/common/Button";
import { Badge } from "@/components/common/Badge";
import {
  useSettings,
  useSettingsHistory,
  useCheckSettings,
  useSaveSettings,
  useTestConnection,
} from "@/lib/api/hooks";
import { useProject } from "@/lib/project";
import { People } from "@/components/settings/People";
import type { DiffEntry, TestResult } from "@/lib/api/schemas";
import { changesFrom, type Draft } from "@/lib/settings";

// How a list is typed in a box: commands split on spaces, names and paths on commas.
const LIST_FIELDS = {
  test_command: " ",
  lint_command: " ",
  typecheck_command: " ",
  blocked_paths: ",",
  approvers: ",",
} as const;

function toText(list: string[], sep: string): string {
  return list.join(sep === "," ? ", " : " ");
}

function toList(text: string, sep: string): string[] {
  return text
    .split(sep === "," ? "," : /\s+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

function show(value: unknown): string {
  if (value === null || value === undefined) return "(not set)";
  if (Array.isArray(value)) return value.length ? value.join(" ") : "(empty)";
  return String(value);
}

function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1 text-xs">
      <span className="font-medium text-body">{label}</span>
      {children}
      {hint && <span className="text-muted">{hint}</span>}
    </label>
  );
}

const inputClass =
  "min-h-[38px] px-3 border border-border rounded-control bg-background text-body text-xs font-mono focus-visible:outline-2 focus-visible:outline-accent";

function TestButton({ label, run }: { label: string; run: () => Promise<TestResult> }) {
  const [result, setResult] = useState<TestResult | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <div className="flex items-center gap-2 flex-wrap">
      <Button
        size="sm"
        variant="secondary"
        disabled={busy}
        onClick={async () => {
          setBusy(true);
          try {
            setResult(await run());
          } catch (e) {
            setResult({ ok: false, message: (e as Error).message });
          } finally {
            setBusy(false);
          }
        }}
      >
        {busy ? "Testing…" : label}
      </Button>
      {result && (
        <span role="status" className={`text-xs ${result.ok ? "text-success-text" : "text-danger"}`}>
          {result.message}
        </span>
      )}
    </div>
  );
}

export default function SettingsPage() {
  const { data: settings, isLoading, error } = useSettings();
  // The sidebar's project picks what this page edits: one project, or (All) the shared settings.
  const { project, setProject } = useProject();
  const { data: history } = useSettingsHistory();
  const checkSettings = useCheckSettings();
  const saveSettings = useSaveSettings();
  const testConnection = useTestConnection();

  const [draft, setDraft] = useState<Draft | null>(null);
  const [review, setReview] = useState<{ diff: DiffEntry[]; problems: string[] } | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (settings) setDraft({ global: settings.global, services: settings.services });
  }, [settings]);

  const changes = useMemo(
    () => (settings && draft ? changesFrom(settings, draft) : []),
    [settings, draft]
  );

  if (isLoading || !draft || !settings) {
    return <p className="text-sm text-muted">{error ? `Could not load settings: ${(error as Error).message}` : "Loading settings…"}</p>;
  }

  const setGlobal = (patch: Partial<Draft["global"]>) => {
    setReview(null);
    setSaved(false);
    setDraft({ ...draft, global: { ...draft.global, ...patch } });
  };
  const setService = (name: string, patch: Partial<Draft["services"][string]>) => {
    setReview(null);
    setSaved(false);
    setDraft({ ...draft, services: { ...draft.services, [name]: { ...draft.services[name], ...patch } } });
  };

  const shown = project && draft.services[project] ? project : null;
  const ownHistory = (history ?? []).filter((h) =>
    h.diff.some((d) => (shown ? d.path[0] === "services" && d.path[1] === shown : d.path[0] !== "services"))
  );

  const onReview = async () => setReview(await checkSettings.mutateAsync(changes));
  const onSave = async () => {
    await saveSettings.mutateAsync(changes);
    setReview(null);
    setSaved(true);
  };

  return (
    <div className="flex flex-col gap-6 max-w-4xl w-full mx-auto pb-24">
      <Header
        title={shown ? `Settings: ${shown}` : "Settings: all projects"}
        subtitle={`Saved to ${settings.file}. Only the fields below can be changed here.`}
      />

      {saved && (
        <div role="status" className="bg-success-soft border border-success/20 text-success-text rounded-card p-4 text-sm">
          Saved. The dashboard uses it now. Restart <code className="font-mono">adlc serve</code> so the runner uses it too.
        </div>
      )}

      {shown ? (
        <p className="text-xs text-muted">
          Settings for <strong className="text-body">{shown}</strong> only. Keys, budgets and the mode are shared by every
          project:{" "}
          <button type="button" className="text-accent-text underline" onClick={() => setProject(null)}>
            switch to All projects
          </button>{" "}
          to edit them.
        </p>
      ) : (
      <>
      <section className="bg-surface border border-border rounded-card p-5 flex flex-col gap-4" aria-label="Keys">
        <div>
          <h2 className="font-heading font-semibold text-base text-body">Keys</h2>
          <p className="text-xs text-muted">
            Keys live only in v2/.env and are never shown or sent to the browser. Edit that file, then restart.
          </p>
        </div>
        <ul className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          {settings.keys.map((k) => (
            <li key={k.name} className="flex items-center justify-between text-xs border border-border rounded-control px-3 py-2">
              <span className="text-body">{k.name}</span>
              <Badge variant={k.set ? "success" : "neutral"} className="text-[10px]">
                {k.set ? "Set" : "Not set"}
              </Badge>
            </li>
          ))}
        </ul>
        <div className="flex flex-col gap-2">
          <TestButton label="Test Jira" run={() => testConnection.mutateAsync({ what: "jira" })} />
          <TestButton label="Test model key" run={() => testConnection.mutateAsync({ what: "model" })} />
        </div>
        <p className="text-[11px] text-muted">Tests only read: they write nothing to Jira and never call a paid model.</p>
      </section>

      <section className="bg-surface border border-border rounded-card p-5 flex flex-col gap-4" aria-label="General">
        <h2 className="font-heading font-semibold text-base text-body">General</h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <Field label="Mode" hint="Analysis only stops after the root cause: no fix is written">
            <select className={inputClass} value={draft.global.mode} onChange={(e) => setGlobal({ mode: e.target.value as "full" | "rca_only" })}>
              <option value="full">Full: analysis and fix</option>
              <option value="rca_only">Analysis only</option>
            </select>
          </Field>
          <Field label="Days a gate may wait" hint="Then the run is closed">
            <input className={inputClass} inputMode="numeric" value={draft.global.gate_timeout_days}
              onChange={(e) => setGlobal({ gate_timeout_days: Number(e.target.value) || 0 })} />
          </Field>
          <Field label="Budget per ticket (USD)" hint="Must cover the analysis and fix budgets">
            <input className={inputClass} value={draft.global.run_usd} onChange={(e) => setGlobal({ run_usd: e.target.value })} />
          </Field>
          <Field label="Budget per day (USD)" hint="New runs stop when it is used up">
            <input className={inputClass} value={draft.global.day_usd} onChange={(e) => setGlobal({ day_usd: e.target.value })} />
          </Field>
          <Field label="Approvers" hint="Names that may decide at a gate, separated by commas. Empty: anyone">
            <input className={inputClass} value={toText(draft.global.approvers, ",")}
              onChange={(e) => setGlobal({ approvers: toList(e.target.value, ",") })} />
          </Field>
        </div>
      </section>

      <section className="bg-surface border border-border rounded-card p-5 flex flex-col gap-3" aria-label="Projects">
        <h2 className="font-heading font-semibold text-base text-body">Project settings</h2>
        <p className="text-xs text-muted">Each project has its own branch, commands and approvers. Pick one to edit it.</p>
        <div className="flex flex-wrap gap-2">
          {Object.keys(draft.services).map((name) => (
            <Button key={name} size="sm" variant="secondary" onClick={() => setProject(name)}>
              {name}
            </Button>
          ))}
        </div>
      </section>
      <People />
      </>
      )}

      {Object.entries(draft.services).filter(([name]) => name === shown).map(([name, s]) => (
        <section key={name} className="bg-surface border border-border rounded-card p-5 flex flex-col gap-4" aria-label={`Project ${name}`}>
          <div className="flex items-start justify-between gap-3 flex-wrap">
            <div>
              <h2 className="font-heading font-semibold text-base text-body">{name}</h2>
              <p className="text-xs text-muted font-mono">{s.repo}</p>
            </div>
            <TestButton label="Test repo" run={() => testConnection.mutateAsync({ what: "repo", service: name })} />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Field label="Target branch" hint="Fixes merge here, e.g. ota/1.0.6">
              <input className={inputClass} value={s.target_branch} onChange={(e) => setService(name, { target_branch: e.target.value })} />
            </Field>
            {(Object.keys(LIST_FIELDS) as (keyof typeof LIST_FIELDS)[]).map((field) => (
              <Field
                key={field}
                label={field.replace("_", " ").replace(/^./, (c) => c.toUpperCase())}
                hint={LIST_FIELDS[field] === "," ? "Separated by commas" : "The command and its arguments, separated by spaces"}
              >
                <input className={inputClass} aria-label={`${name} ${field}`} value={toText(s[field], LIST_FIELDS[field])}
                  onChange={(e) => setService(name, { [field]: toList(e.target.value, LIST_FIELDS[field]) })} />
              </Field>
            ))}
            <label className="flex items-center gap-2 text-xs text-body">
              <input type="checkbox" checked={s.accept_reports} onChange={(e) => setService(name, { accept_reports: e.target.checked })} />
              Work on bugs people report, with no crash in Sentry
            </label>
          </div>
        </section>
      ))}

      {review && (
        <section className="bg-surface border border-border rounded-card p-5 flex flex-col gap-3" aria-label="Review">
          <h2 className="font-heading font-semibold text-base text-body">Review before saving</h2>
          {review.problems.length > 0 ? (
            <ul className="text-sm text-danger list-disc pl-5">
              {review.problems.map((p) => <li key={p}>{p}</li>)}
            </ul>
          ) : (
            <ul className="text-xs flex flex-col gap-1.5">
              {review.diff.map((d) => (
                <li key={d.path.join(".")} className="font-mono">
                  <span className="text-body font-semibold">{d.path.join(".")}</span>: <span className="text-danger line-through">{show(d.old)}</span> → <span className="text-success-text">{show(d.new)}</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      <section className="bg-surface border border-border rounded-card p-5 flex flex-col gap-3" aria-label="History">
        <h2 className="font-heading font-semibold text-base text-body">History</h2>
        {!ownHistory.length ? (
          <p className="text-xs text-muted">No changes from the dashboard yet.</p>
        ) : (
          <ul className="text-xs flex flex-col gap-2">
            {ownHistory.map((h) => (
              <li key={h.at} className="border-b border-border pb-2">
                <span className="text-muted">{new Date(h.at).toLocaleString()} by {h.by ?? "someone"}: </span>
                {h.diff.map((d) => `${d.path.join(".")} ${show(d.old)} → ${show(d.new)}`).join("; ")}
              </li>
            ))}
          </ul>
        )}
      </section>

      <div className="fixed bottom-0 left-0 right-0 md:left-[232px] bg-surface border-t border-border px-6 py-3 flex items-center justify-end gap-3">
        <span className="text-xs text-muted mr-auto">
          {changes.length === 0 ? "No changes" : `${changes.length} change${changes.length > 1 ? "s" : ""} not saved`}
        </span>
        <Button size="sm" variant="secondary" disabled={!changes.length} onClick={() => { setDraft({ global: settings.global, services: settings.services }); setReview(null); }}>
          Undo all
        </Button>
        {review && review.problems.length === 0 ? (
          <Button size="sm" variant="primary" disabled={saveSettings.isPending} onClick={onSave}>
            {saveSettings.isPending ? "Saving…" : "Save"}
          </Button>
        ) : (
          <Button size="sm" variant="primary" disabled={!changes.length || checkSettings.isPending} onClick={onReview}>
            Review changes
          </Button>
        )}
      </div>
    </div>
  );
}
