import { describe, expect, it } from "vitest";
import { formatDate, formatDeadline, formatSar, sumMoney } from "../lib/format";

describe("financial and deadline formatting", () => {
  it("formats decimal strings as SAR without aggregating floats", () => {
    expect(formatSar("1234567.89")).toBe("SAR 1,234,567.89");
    expect(sumMoney(["0.10", "0.20", "1234567.89"])).toBe("1234568.19");
  });

  it("formats exact dates and deadline states", () => {
    expect(formatDate("2026-07-31")).toBe("31 Jul 2026");
    expect(formatDeadline(-4)).toBe("Overdue by 4 days");
    expect(formatDeadline(0)).toBe("Due today");
    expect(formatDeadline(6)).toBe("6 days remaining");
    expect(formatDeadline(null)).toBe("No configured deadline");
  });
});
