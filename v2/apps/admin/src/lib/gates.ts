// What each human gate is called on screen. The API keeps "spec" and "merge" as stored values.
export const GATE_LABEL: Record<string, string> = {
  spec: "Gate 1: review the analysis",
  merge: "Gate 2: review the fix",
};

export function gateLabel(gate: string): string {
  return GATE_LABEL[gate] ?? `${gate} gate`;
}
