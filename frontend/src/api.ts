export const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "/api/v1";
export type TokenResponse = { access_token: string; token_type: string; expires_in: number };
export type User = { id: string; email: string; role: "analyst" | "admin" };
export type QueueAssessment = { id: string; score: number; risk_band: string; confidence: number; scoring_version: string; assessed_at: string };
export type ClaimQueueItem = { id: string; policy_ref: string; parcel_id: string; district: string; claimed_crop: string; loss_date: string; claim_date: string; status: string; latest_assessment: QueueAssessment | null };
export type ClaimQueueResponse = { items: ClaimQueueItem[]; next_cursor: string | null };

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) { super(message); this.name = "ApiError"; this.status = status; }
}

async function parseResponse<T>(response: Response): Promise<T> {
  const body = (await response.json().catch(() => null)) as { detail?: string } | T | null;
  if (!response.ok) {
    const message = body && typeof body === "object" && "detail" in body ? body.detail : "Request failed";
    throw new ApiError(response.status, typeof message === "string" ? message : "Request failed");
  }
  return body as T;
}

export async function login(email: string, password: string): Promise<TokenResponse> {
  const response = await fetch(API_BASE + "/auth/token", { method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" }, body: new URLSearchParams({ username: email, password }) });
  return parseResponse<TokenResponse>(response);
}

export async function getCurrentUser(token: string): Promise<User> {
  const response = await fetch(API_BASE + "/auth/me", { headers: { Authorization: "Bearer " + token } });
  return parseResponse<User>(response);
}

export type ClaimFilters = { status: string; riskBand: string; limit: number; cursor: string | null };
export async function getClaims(token: string, filters: ClaimFilters): Promise<ClaimQueueResponse> {
  const params = new URLSearchParams({ limit: String(filters.limit) });
  if (filters.status) params.set("status", filters.status);
  if (filters.riskBand) params.set("risk_band", filters.riskBand);
  if (filters.cursor) params.set("cursor", filters.cursor);
  const response = await fetch(API_BASE + "/claims?" + params.toString(), { headers: { Authorization: "Bearer " + token } });
  return parseResponse<ClaimQueueResponse>(response);
}
