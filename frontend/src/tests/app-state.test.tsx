import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { reconciliationFixture } from "./fixtures";

describe("run state", () => {
  afterEach(() => vi.restoreAllMocks());

  it("keeps the last successful result visible when a refresh fails", async () => {
    let postCount = 0;
    vi.spyOn(window, "fetch").mockImplementation((input) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes("/healthz")) {
        return Promise.resolve(new Response(JSON.stringify({ status: "ok", tenant: "elect-group", environment: "dev", signing: "local-dev", evidence: "not-persisted" }), { status: 200 }));
      }
      postCount += 1;
      if (postCount === 1) return Promise.resolve(new Response(JSON.stringify(reconciliationFixture()), { status: 200 }));
      return Promise.resolve(new Response(JSON.stringify({ detail: "No invoices found for the period." }), { status: 422 }));
    });

    const user = userEvent.setup();
    render(<App />);
    const runButton = screen.getAllByRole("button", { name: "Run reconciliation" })[0]!;
    await user.click(runButton);
    expect(await screen.findByText("24 ledger-posted invoices have no accepted authority record.")).toBeVisible();

    fireEvent.change(screen.getByLabelText("Period start"), { target: { value: "2025-01-01" } });
    fireEvent.change(screen.getByLabelText("Period end"), { target: { value: "2025-01-31" } });
    await user.click(runButton);

    expect(await screen.findByText("Refresh failed. Previous successful run remains visible.")).toBeVisible();
    expect(screen.getByText("24 ledger-posted invoices have no accepted authority record.")).toBeVisible();
    await waitFor(() => expect(postCount).toBe(2));
  });
});
