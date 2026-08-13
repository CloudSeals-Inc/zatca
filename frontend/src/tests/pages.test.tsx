import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { AnimatedPage } from "../components/ui";
import { ExceptionTable } from "../components/data-table/ExceptionTable";
import { EvidencePage } from "../features/evidence/EvidencePage";
import { OverviewPage } from "../features/overview/OverviewPage";
import { ReconciliationPage } from "../features/reconciliation/ReconciliationPage";
import { reconciliationFixture } from "./fixtures";

describe("assurance views", () => {
  it("renders attention-required and clean verdicts from is_clean", () => {
    const data = reconciliationFixture();
    const { rerender } = render(<OverviewPage data={data} health={null} onNavigate={vi.fn()} onSelectException={vi.fn()} onSelectProperty={vi.fn()} />);
    expect(screen.getByText("24 ledger-posted invoices have no accepted authority record.")).toBeInTheDocument();
    rerender(<OverviewPage data={reconciliationFixture({ is_clean: true, exception_count: 0, overdue_count: 0, critical_count: 0, exposure_sar: "0" })} health={null} onNavigate={vi.fn()} onSelectException={vi.fn()} onSelectProperty={vi.fn()} />);
    expect(screen.getByText("All returned populations reconcile without a filing exposure.")).toBeInTheDocument();
  });

  it("distinguishes development signer and null evidence", () => {
    render(<EvidencePage data={reconciliationFixture()} health={{ status: "ok", tenant: "elect-group", environment: "dev", signing: "local-dev", evidence: "not-persisted" }} />);
    expect(screen.getByText("The demonstration record can be signed, but it is not persisted as production evidence.")).toBeInTheDocument();
    expect(screen.getByText("Local development")).toBeInTheDocument();
  });

  it("switches differences and discloses capped returned identifiers", async () => {
    const user = userEvent.setup();
    render(<ReconciliationPage data={reconciliationFixture()} />);
    await user.click(screen.getByRole("tab", { name: "Invoice drill-down" }));
    expect(screen.getByText("Showing 2 of 24 invoice numbers returned by this run.")).toBeInTheDocument();
    await user.click(screen.getByRole("radio", { name: /A \\ C/ }));
    expect(screen.getByText("Showing 1 of 2 invoice numbers returned by this run.")).toBeInTheDocument();
  });

  it("filters loaded exceptions by global search", async () => {
    const user = userEvent.setup();
    render(<ExceptionTable rows={reconciliationFixture().exceptions} onSelect={vi.fn()} />);
    await user.type(screen.getByPlaceholderText("Search invoice, property or owner"), "DMM01-100143");
    expect(screen.getByText("DMM01-100143")).toBeInTheDocument();
    expect(screen.queryByText("RUH01-101482")).not.toBeInTheDocument();
  });

  it("remains readable when reduced motion is requested", () => {
    render(<AnimatedPage pageKey="test"><p>Stable assurance content</p></AnimatedPage>);
    expect(screen.getByText("Stable assurance content")).toBeVisible();
  });
});
