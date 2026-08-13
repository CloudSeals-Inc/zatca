import type { DifferenceKey, ExceptionCategory, Priority } from "../types/api";

export const CATEGORY_META: Record<ExceptionCategory, { label: string; description: string }> = {
  never_submitted: { label: "Never submitted", description: "Raised in the property system but no submission record exists." },
  no_response: { label: "No response", description: "Submitted, but no authority acknowledgement was retained." },
  rejected: { label: "Rejected", description: "The authority returned a rejection response." },
  accepted_with_warning: { label: "Accepted with warning", description: "Accepted by the authority with a warning that requires review." },
  chain_break: { label: "Chain break", description: "Counter sequence or hash linkage is not intact within a generation unit." },
  value_mismatch: { label: "Value mismatch", description: "Property-system and ledger values do not agree." },
  not_posted: { label: "Not posted", description: "Raised in the property system but not recognised in the ledger." },
  posted_not_accepted: { label: "Posted, not accepted", description: "Carried in the ledger with no accepted authority record; this is filing exposure." },
};

export const PRIORITY_WEIGHT: Record<Priority, number> = {
  critical: 0,
  high: 1,
  medium: 2,
  low: 3,
};

export const DIFFERENCE_META: Record<DifferenceKey, {
  label: string;
  notation: string;
  description: string;
  exposure: boolean;
}> = {
  issued_not_accepted: {
    label: "Issued, not accepted",
    notation: "A \\ B",
    description: "Raised in the property system with no accepted authority record.",
    exposure: false,
  },
  accepted_not_issued: {
    label: "Accepted, not issued",
    notation: "B \\ A",
    description: "Accepted by the authority but absent from the property system.",
    exposure: false,
  },
  issued_not_posted: {
    label: "Issued, not posted",
    notation: "A \\ C",
    description: "Raised in the property system but not recognised in the ledger.",
    exposure: false,
  },
  posted_not_accepted: {
    label: "Posted, not accepted",
    notation: "C \\ B",
    description: "In the ledger and return with no accepted authority record.",
    exposure: true,
  },
};
