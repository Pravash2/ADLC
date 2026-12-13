"use client";

import React, { useEffect, useState } from "react";
import { usePathname } from "next/navigation";
import { Button } from "./Button";

export const TOUR_DONE_KEY = "adlc-tour-done";
export const TOUR_EVENT = "adlc:tour"; // the sidebar's "Take the tour" fires this

export const TOUR_STEPS = [
  {
    title: "The pipeline",
    body: "Every Jira bug ADLC works on is a card. It moves left to right: analyse, your review, fix, checks, your review, done.",
  },
  {
    title: "Two gates are yours",
    body: "The orange columns wait for you. Gate 1: do you agree with the root cause? Gate 2: did you merge the fix? ADLC never merges by itself.",
  },
  {
    title: "A ticket page",
    body: "Open a card to read the analysis, the fix as a patch, what it cost and, with Langfuse, the trace of every step.",
  },
  {
    title: "Skills and tools",
    body: "The Agents page shows the plan, the connections and the skill files the agent follows for each repo.",
  },
  {
    title: "Is it healthy?",
    body: "Health shows whether the runner, Docker and the budget are fine. Every button has a ? that says what it does and what it costs.",
  },
] as const;

// A five-step welcome, shown once. Skip it any time; replay it from the sidebar.
export function Tour() {
  const [step, setStep] = useState<number | null>(null);
  const pathname = usePathname();

  useEffect(() => {
    if (!window.localStorage.getItem(TOUR_DONE_KEY)) setStep(0);
    const replay = () => setStep(0);
    window.addEventListener(TOUR_EVENT, replay);
    return () => window.removeEventListener(TOUR_EVENT, replay);
  }, []);

  if (step === null || pathname === "/login") return null;

  const close = () => {
    window.localStorage.setItem(TOUR_DONE_KEY, "1");
    setStep(null);
  };
  const current = TOUR_STEPS[step];
  const last = step === TOUR_STEPS.length - 1;

  return (
    <div className="fixed inset-0 z-50 bg-black/30 flex items-center justify-center p-4">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="tour-title"
        className="bg-surface border border-border rounded-card shadow-lg max-w-md w-full p-6 flex flex-col gap-4"
      >
        <span className="text-xs text-muted">
          Step {step + 1} of {TOUR_STEPS.length}
        </span>
        <h2 id="tour-title" className="font-heading font-semibold text-lg text-body">
          {current.title}
        </h2>
        <p className="text-sm text-body leading-relaxed">{current.body}</p>
        <div className="flex items-center justify-between pt-2">
          <button type="button" onClick={close} className="text-xs text-muted hover:text-body">
            Skip the tour
          </button>
          <div className="flex gap-2">
            {step > 0 && (
              <Button size="sm" variant="secondary" onClick={() => setStep(step - 1)}>
                Back
              </Button>
            )}
            <Button size="sm" variant="primary" onClick={last ? close : () => setStep(step + 1)}>
              {last ? "Done" : "Next"}
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
