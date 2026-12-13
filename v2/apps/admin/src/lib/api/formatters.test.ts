import { describe, it, expect } from "vitest";
import { formatMoney, formatMinutes } from "./formatters";

describe("formatMoney", () => {
  it("formats decimal string correctly without converting to float", () => {
    expect(formatMoney("0.38")).toBe("$0.38");
    expect(formatMoney("12.5")).toBe("$12.50");
    expect(formatMoney("1000")).toBe("$1,000.00");
    expect(formatMoney("0")).toBe("$0.00");
    expect(formatMoney("1234567.89")).toBe("$1,234,567.89");
    expect(formatMoney("")).toBe("$0.00");
  });

  it("handles negative values", () => {
    expect(formatMoney("-5.20")).toBe("-$5.20");
  });
});

describe("formatMinutes", () => {
  it("formats minutes and hours", () => {
    expect(formatMinutes(34)).toBe("34 min");
    expect(formatMinutes(0.1)).toBe("under 1 min");
    expect(formatMinutes(70)).toBe("1h 10m");
    expect(formatMinutes(120)).toBe("2h");
  });
});

