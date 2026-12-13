// One place for what every action button does, what it costs and what it writes.
// The "?" next to a button, and the first-visit tour, both read from here.

export interface Help {
  what: string;
  cost: string; // money spent or outside systems changed; "Nothing" when free and local
}

export const HELP = {
  syncJira: {
    what: "Picks up Jira bugs that have the ready-for-agent label and starts working on them.",
    cost: "Adds a label and a comment in Jira. Analysing a ticket uses a few cents of model credit.",
  },
  startRun: {
    what: "Runs one ticket now, from the analysis up to the first gate.",
    cost: "Uses model credit, usually a few cents.",
  },
  approveAnalysis: {
    what: "Agrees with the root cause. The agent then writes the fix in a sandbox and runs the tests.",
    cost: "Uses model credit for the fix.",
  },
  reviseAnalysis: {
    what: "Sends the analysis back once, with your note as a hint. Only one second look is allowed.",
    cost: "Uses model credit for the new analysis.",
  },
  approveMerge: {
    what: "Records that you merged the fix. ADLC never merges by itself.",
    cost: "Moves the Jira ticket to Done.",
  },
  reject: {
    what: "Stops work on this ticket. Say why, so the agent and the team can learn from it.",
    cost: "Adds a comment in Jira.",
  },
  trace: {
    what: "Opens every step of this ticket in Langfuse: time, model, tokens and cost.",
    cost: "Nothing.",
  },
} as const satisfies Record<string, Help>;

export type HelpKey = keyof typeof HELP;
