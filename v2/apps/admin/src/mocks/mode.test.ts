import { describe, it, expect } from "vitest";
import { handlers } from "./handlers";
import { apiMode, LIVE_PATHS, mocksEnabled, selectHandlers } from "./mode";

const paths = (list: typeof handlers) =>
  list.map((h) => String((h.info as { path?: unknown }).path));

describe("API mode", () => {
  it("defaults to mock, and only hybrid or live change it", () => {
    expect(apiMode(undefined)).toBe("mock");
    expect(apiMode("mock")).toBe("mock");
    expect(apiMode("nonsense")).toBe("mock");
    expect(apiMode("hybrid")).toBe("hybrid");
    expect(apiMode("live")).toBe("live");
  });

  it("starts the mock server in mock and hybrid mode, never in live mode", () => {
    expect(mocksEnabled("mock")).toBe(true);
    expect(mocksEnabled("hybrid")).toBe(true);
    expect(mocksEnabled("live")).toBe(false);
  });
});

describe("which endpoints stay mocked", () => {
  it("in mock mode every handler is kept (the default, and what the tests use)", () => {
    expect(selectHandlers(handlers, "mock")).toHaveLength(handlers.length);
  });

  it("in hybrid mode the board, the work item page and approvals go to the real backend", () => {
    const kept = paths(selectHandlers(handlers, "hybrid"));

    for (const live of LIVE_PATHS) {
      expect(kept.filter((p) => p.includes(live))).toEqual([]);
    }
    expect(kept.some((p) => p.endsWith("/work-items/:id/runs"))).toBe(false);
  });

  it("in hybrid mode the setup wizard, the role switcher and the other pages stay mocked", () => {
    const kept = paths(selectHandlers(handlers, "hybrid"));

    for (const endpoint of ["/me", "/setup/status", "/setup/save", "/agents", "/metrics", "/events"]) {
      expect(kept.some((p) => p.endsWith(endpoint))).toBe(true);
    }
  });
});
