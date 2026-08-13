import { afterEach, describe, expect, it, vi } from "vitest";
import { runReconciliation, validateRunRequest } from "../lib/api";

describe("typed API client", () => {
  afterEach(() => vi.restoreAllMocks());

  it("validates reversed periods before sending a POST", () => {
    expect(validateRunRequest({ periodStart: "2026-08-01", periodEnd: "2026-07-01", properties: "" })).toContain("must not precede");
  });

  it("surfaces safe 422 server detail without automatic retries", async () => {
    const fetchMock = vi.spyOn(window, "fetch").mockResolvedValue(new Response(JSON.stringify({ detail: "No invoices found for the period." }), { status: 422, headers: { "Content-Type": "application/json" } }));
    await expect(runReconciliation({ periodStart: "2026-07-01", periodEnd: "2026-07-31", properties: "" })).rejects.toMatchObject({ status: 422, detail: "No invoices found for the period." });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
