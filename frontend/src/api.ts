import type { MultiPolygon, Polygon } from "geojson";

const configuredApiBase = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/+$/, "");
const apiOrigin = configuredApiBase.replace(/\/api\/v1$/, "");
export const API_BASE = apiOrigin + "/api/v1";
export type TokenResponse = { access_token: string; token_type: string; expires_in: number };
export type User = { id: string; email: string; role: "analyst" | "admin" };
export type QueueAssessment = { id: string; score: number; risk_band: string; confidence: number; scoring_version: string; assessed_at: string };
export type ClaimQueueItem = { id: string; policy_ref: string; parcel_id: string; district: string; claimed_crop: string; loss_date: string; claim_date: string; status: string; latest_assessment: QueueAssessment | null };
export type ClaimQueueResponse = { items: ClaimQueueItem[]; next_cursor: string | null };
export type BenchmarkMetrics = { k: number; precision_at_k: number; recall_at_k: number; top_decile_lift: number };
export type ScenarioBenchmark = { result_type: string; disclaimer: string; target_definition: string; interpretation_note: string; scoring_version: string; scenario_count: number; review_priority_count: number; missing_data_rate: number; metrics: BenchmarkMetrics; component_ablation: Record<string, BenchmarkMetrics>; scenarios: { scenario_id: string; archetype: string; review_priority: boolean; score: number; missing_components: string[] }[] };
export type Claim = { id: string; policy_ref: string; parcel_id: string; claimed_crop: string; loss_date: string; claim_date: string; claimed_area_ha: number; claimed_loss_pct: number; status: string; source_ref: string | null };
export type ParcelEvidence = { id: string; parcel_ref: string; geometry: Polygon | MultiPolygon; area_ha: number; district: string; crop: string; season: string; metadata: Record<string, unknown> };
export type AssessmentFlag = { code: string; severity: string; feature_values: Record<string, unknown>; threshold: number | Record<string, number>; explanation: string };
export type Assessment = { id: string; assessed_at: string; score: number; risk_band: string; confidence: number; component_scores: Record<string, unknown>; flags: AssessmentFlag[]; feature_values: Record<string, unknown>; missing_inputs: string[]; scoring_version: string; config_hash: string; input_hash: string; cohort_percentile: number | null; model_version: string | null };
export type Observation = { id: string; window_start: string; window_end: string; source: string; composite_id: string | null; mean_ndvi: number | null; valid_pixel_pct: number | null; cloud_free_obs_count: number; coverage_metadata: Record<string, unknown> };
export type Review = { id: string; claim_id: string; assessment_id: string; reviewer_id: string; decision: "clear" | "request_evidence" | "field_visit_required"; notes: string | null; created_at: string };
export type ClaimDetailResponse = { claim: Claim; parcel: ParcelEvidence; assessment: Assessment | null; observations: Observation[]; reviews: Review[]; disclaimer: string };
export type JobRun = { id: string; job_type: string; status: string; attempt: number; error_summary: string | null; output_ref: Record<string, string> };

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

export async function getScenarioBenchmark(token: string): Promise<ScenarioBenchmark> {
  const response = await fetch(API_BASE + "/benchmarks/scenarios", { headers: { Authorization: "Bearer " + token } });
  return parseResponse<ScenarioBenchmark>(response);
}

export async function getClaim(token: string, claimId: string): Promise<ClaimDetailResponse> {
  const response = await fetch(API_BASE + "/claims/" + claimId, { headers: { Authorization: "Bearer " + token } });
  return parseResponse<ClaimDetailResponse>(response);
}

export async function requestAssessment(token: string, claimId: string): Promise<{ job_id: string; status: string }> {
  const response = await fetch(API_BASE + "/claims/" + claimId + "/assessments", { method: "POST", headers: { Authorization: "Bearer " + token } });
  return parseResponse(response);
}

async function downloadFile(token: string, path: string, filename: string): Promise<void> {
  const response = await fetch(API_BASE + path, { headers: { Authorization: "Bearer " + token } });
  if (!response.ok) throw new ApiError(response.status, "Download failed");
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

export function downloadClaimReport(token: string, claimId: string): Promise<void> {
  return downloadFile(token, "/claims/" + claimId + "/evidence.pdf", "claim-evidence.pdf");
}

export function downloadClaimQueue(token: string, filters: { status?: string; riskBand?: string } = {}): Promise<void> {
  const params = new URLSearchParams();
  if (filters.status) params.set("status", filters.status);
  if (filters.riskBand) params.set("risk_band", filters.riskBand);
  return downloadFile(token, "/claims/exports/claims.csv" + (params.size ? "?" + params.toString() : ""), "fieldproof-claims.csv");
}

export async function getJob(token: string, jobId: string): Promise<JobRun> {
  const response = await fetch(API_BASE + "/jobs/" + jobId, { headers: { Authorization: "Bearer " + token } });
  return parseResponse(response);
}

export async function submitReview(token: string, claimId: string, payload: { assessment_id: string; decision: Review["decision"]; notes: string }): Promise<Review> {
  const response = await fetch(API_BASE + "/claims/" + claimId + "/reviews", { method: "POST", headers: { Authorization: "Bearer " + token, "Content-Type": "application/json" }, body: JSON.stringify(payload) });
  return parseResponse(response);
}
