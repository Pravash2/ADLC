import type { Settings, SettingsChange } from "@/lib/api/schemas";

export type Draft = Pick<Settings, "global" | "services">;

// Every field that differs from what was loaded, as the API's changes.
export function changesFrom(original: Draft, draft: Draft): SettingsChange[] {
  const out: SettingsChange[] = [];
  const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
  const globalPaths: Record<keyof Draft["global"], string[]> = {
    mode: ["mode"],
    run_usd: ["caps", "run_usd"],
    day_usd: ["caps", "day_usd"],
    approvers: ["approvers"],
    gate_timeout_days: ["gate_timeout_days"],
  };
  for (const [field, path] of Object.entries(globalPaths) as [keyof Draft["global"], string[]][]) {
    if (!same(original.global[field], draft.global[field])) out.push({ path, value: draft.global[field] });
  }
  for (const [name, service] of Object.entries(draft.services)) {
    for (const [field, value] of Object.entries(service)) {
      if (field === "repo") continue; // read-only here
      const before = original.services[name]?.[field as keyof typeof service];
      if (!same(before, value)) out.push({ path: ["services", name, field], value });
    }
  }
  return out;
}
