import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import React from "react";
import LearningPage from "./page";

let data: unknown = null;
vi.mock("@/lib/api/hooks", () => ({ useLearning: () => ({ data, isLoading: false, error: null }) }));
vi.mock("@/lib/project", () => ({ useProject: () => ({ project: null }) }));
vi.mock("@/components/layout/Header", () => ({ Header: ({ title }: { title: string }) => <h1>{title}</h1> }));

describe("LearningPage", () => {
  it("says what will appear when nothing was decided yet", () => {
    data = { decisions: 0, gates: [], first_try_rate: null, reasons: [], themes: [], unmatched: 0 };
    render(<LearningPage />);
    expect(screen.getByText(/Nothing decided yet/)).toBeInTheDocument();
  });

  it("shows the first-try rate, the suggestions and the reasons", () => {
    data = {
      decisions: 2,
      gates: [{ gate: "rca", approved: 1, rejected: 1, changes_requested: 0 }],
      first_try_rate: 0.5,
      reasons: [{ ticket: "MOB-1", gate: "rca", decision: "rejected", comment: "wrong file", by: "Ada", at: "2026-12-12T10:00:00Z" }],
      themes: [{ code: "wrong_place", label: "It looked in the wrong file", count: 1, tickets: ["MOB-1"], suggestion: "Make the evidence point the right way" }],
      unmatched: 0,
    };
    render(<LearningPage />);
    expect(screen.getByText("50%")).toBeInTheDocument();
    expect(screen.getByText("It looked in the wrong file")).toBeInTheDocument();
    expect(screen.getByText("wrong file")).toBeInTheDocument();
  });
});
