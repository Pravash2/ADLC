import { describe, it, expect, beforeEach } from "vitest";
import { render, screen, fireEvent, act } from "@testing-library/react";
import React from "react";
import { Tour, TOUR_DONE_KEY, TOUR_EVENT, TOUR_STEPS } from "./Tour";

describe("Tour", () => {
  beforeEach(() => window.localStorage.clear());

  it("shows on the first visit and can be walked through to the end", () => {
    render(<Tour />);
    expect(screen.getByRole("dialog")).toHaveTextContent(TOUR_STEPS[0].title);
    for (let i = 1; i < TOUR_STEPS.length; i++) {
      fireEvent.click(screen.getByRole("button", { name: "Next" }));
    }
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(window.localStorage.getItem(TOUR_DONE_KEY)).toBe("1");
  });

  it("stays away after it was skipped, and comes back when asked", () => {
    render(<Tour />);
    fireEvent.click(screen.getByRole("button", { name: "Skip the tour" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    act(() => {
      window.dispatchEvent(new Event(TOUR_EVENT));
    });
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("does not show to someone who already saw it", () => {
    window.localStorage.setItem(TOUR_DONE_KEY, "1");
    render(<Tour />);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});
