export type HealthResponse = {
  status: string;
  tenant: string;
  environment: string;
  signing: string;
  evidence: string;
};

export type PopulationTotals = {
  count: number;
  net_total: string;
  vat_total: string;
};

export type DifferenceKey =
  | "issued_not_accepted"
  | "accepted_not_issued"
  | "issued_not_posted"
  | "posted_not_accepted";

export type DifferenceTotals = {
  count: number;
  net_sar: string;
  vat_sar: string;
  invoices: string[];
  invoice_count_returned: number;
};

export type PropertySummary = {
  property_code: string;
  count: number;
  net_sar: string;
  vat_sar: string;
  overdue: number;
  critical: number;
};

export type ChainFinding = {
  egs_unit_id: string;
  finding_type: string;
  icv_from: number | null;
  icv_to: number | null;
  invoice_number: string | null;
  detail: string;
};

export type ExceptionCategory =
  | "never_submitted"
  | "no_response"
  | "rejected"
  | "accepted_with_warning"
  | "chain_break"
  | "value_mismatch"
  | "not_posted"
  | "posted_not_accepted";

export type Priority = "critical" | "high" | "medium" | "low";

export type ReconciliationException = {
  invoice_number: string | null;
  property_code: string | null;
  category: ExceptionCategory;
  priority: Priority;
  owner: string;
  value_sar: string;
  vat_sar: string;
  detail: string;
  deadline: string | null;
  days_remaining: number | null;
};

export type EvidenceManifest = {
  head_hash: string;
  record_count: number;
  key_id: string;
};

export type ReconciliationResponse = {
  tenant: string;
  run_id: string;
  period: { start: string; end: string };
  properties: string[];
  populations: {
    issued: PopulationTotals;
    accepted: PopulationTotals;
    posted: PopulationTotals;
  };
  differences: Record<DifferenceKey, DifferenceTotals>;
  chain_findings: ChainFinding[];
  exception_summary: Record<string, { count: string; net_sar: string; vat_sar: string }>;
  exposure_sar: string;
  is_clean: boolean;
  exception_count: number;
  exception_count_returned: number;
  overdue_count: number;
  critical_count: number;
  closing_within_7_count: number;
  by_property: PropertySummary[];
  exceptions: ReconciliationException[];
  evidence: EvidenceManifest | null;
};

export type RunRequest = {
  periodStart: string;
  periodEnd: string;
  properties: string;
};
