import type { HealthResponse, ReconciliationResponse, RunRequest } from "../types/api";

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
    public readonly detail: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

const DEFAULT_TIMEOUT_MS = 45_000;

async function requestJson<T>(url: string, init: RequestInit, externalSignal?: AbortSignal): Promise<T> {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort("Request timed out"), DEFAULT_TIMEOUT_MS);
  const abortFromCaller = () => controller.abort(externalSignal?.reason);
  externalSignal?.addEventListener("abort", abortFromCaller, { once: true });

  try {
    const response = await fetch(url, { ...init, signal: controller.signal });
    const body: unknown = await response.json().catch(() => null);
    if (!response.ok) {
      const detail =
        typeof body === "object" && body !== null && "detail" in body && typeof body.detail === "string"
          ? body.detail
          : `The service returned HTTP ${response.status}.`;
      const title = response.status === 400
        ? "Check the selected period"
        : response.status === 422
          ? "Run could not be completed"
          : "Assurance service error";
      throw new ApiError(title, response.status, detail);
    }
    return body as T;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (controller.signal.aborted) {
      throw new ApiError("Request interrupted", 0, "The reconciliation request was cancelled or timed out.");
    }
    throw new ApiError("Cannot reach the assurance service", 0, error instanceof Error ? error.message : "Network error");
  } finally {
    window.clearTimeout(timeout);
    externalSignal?.removeEventListener("abort", abortFromCaller);
  }
}

export function validateRunRequest(request: RunRequest): string | null {
  if (!request.periodStart || !request.periodEnd) return "Choose a period start and end date.";
  if (request.periodEnd < request.periodStart) return "Period end must not precede period start.";
  return null;
}

export function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return requestJson<HealthResponse>("/healthz", { method: "GET" }, signal);
}

export function runReconciliation(request: RunRequest, signal?: AbortSignal): Promise<ReconciliationResponse> {
  const validation = validateRunRequest(request);
  if (validation) throw new ApiError("Check the selected period", 400, validation);
  const params = new URLSearchParams({
    period_start: request.periodStart,
    period_end: request.periodEnd,
  });
  const properties = request.properties
    .split(",")
    .map((value) => value.trim())
    .filter(Boolean)
    .join(",");
  if (properties) params.set("properties", properties);
  return requestJson<ReconciliationResponse>(`/v1/reconciliations?${params.toString()}`, { method: "POST" }, signal);
}
