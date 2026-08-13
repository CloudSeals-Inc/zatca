import type { ReconciliationResponse } from "../types/api";

export function reconciliationFixture(overrides: Partial<ReconciliationResponse> = {}): ReconciliationResponse {
  return {
    tenant: "elect-group",
    run_id: "865ec2c0-c830-4e99-92e2-1d985da21e05",
    period: { start: "2026-07-01", end: "2026-07-31" },
    properties: ["DMM01", "RUH01"],
    populations: {
      issued: { count: 2000, net_total: "9080665.72", vat_total: "1362099.63" },
      accepted: { count: 1976, net_total: "8962476.42", vat_total: "1344371.25" },
      posted: { count: 1998, net_total: "9075124.07", vat_total: "1361262.31" },
    },
    differences: {
      issued_not_accepted: { count: 24, net_sar: "118189.30", vat_sar: "17728.38", invoices: ["DMM01-100143", "RUH01-101482"], invoice_count_returned: 2 },
      accepted_not_issued: { count: 0, net_sar: "0.00", vat_sar: "0.00", invoices: [], invoice_count_returned: 0 },
      issued_not_posted: { count: 2, net_sar: "5582.15", vat_sar: "837.32", invoices: ["RUH01-100100"], invoice_count_returned: 1 },
      posted_not_accepted: { count: 24, net_sar: "118189.30", vat_sar: "17728.38", invoices: ["DMM01-100143", "RUH01-101482"], invoice_count_returned: 2 },
    },
    chain_findings: [{ egs_unit_id: "EGS-DMM01", finding_type: "gap", icv_from: 10, icv_to: 12, invoice_number: "DMM01-100143", detail: "Counter jumps from 10 to 12." }],
    exception_summary: { posted_not_accepted: { count: "24", net_sar: "118189.30", vat_sar: "17728.38" } },
    exposure_sar: "118189.30",
    is_clean: false,
    exception_count: 70,
    exception_count_returned: 2,
    overdue_count: 30,
    critical_count: 30,
    closing_within_7_count: 9,
    by_property: [{ property_code: "DMM01", count: 25, net_sar: "82448.97", vat_sar: "12363.27", overdue: 12, critical: 10 }],
    exceptions: [
      { invoice_number: "DMM01-100143", property_code: "DMM01", category: "posted_not_accepted", priority: "critical", owner: "Tax lead", value_sar: "1298.69", vat_sar: "194.80", detail: "No accepted authority record.", deadline: "2026-07-18", days_remaining: -4 },
      { invoice_number: "RUH01-101482", property_code: "RUH01", category: "never_submitted", priority: "critical", owner: "Finance systems", value_sar: "8969.21", vat_sar: "1345.38", detail: "No submission record.", deadline: "2026-08-19", days_remaining: 7 },
    ],
    evidence: null,
    ...overrides,
  };
}
