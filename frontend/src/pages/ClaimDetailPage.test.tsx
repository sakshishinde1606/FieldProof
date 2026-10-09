import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth";
import { ClaimDetailPage } from "./ClaimDetailPage";

const mapMock = vi.hoisted(() => {
  const mapInstance = { addControl: vi.fn(), addLayer: vi.fn(), addSource: vi.fn(), fitBounds: vi.fn(), on: vi.fn((_event: string, callback: () => void) => callback()), remove: vi.fn() };
  const bounds = { extend: vi.fn(), isEmpty: vi.fn(() => false) };
  return { mapInstance, bounds, Map: vi.fn(() => mapInstance), NavigationControl: vi.fn(), LngLatBounds: vi.fn(() => bounds) };
});

vi.mock("maplibre-gl", () => ({ default: { Map: mapMock.Map, NavigationControl: mapMock.NavigationControl, LngLatBounds: mapMock.LngLatBounds } }));

const detail = {
  claim: { id: "claim-1", policy_ref: "SYNTH-C-0001", parcel_id: "parcel-1", claimed_crop: "wheat", loss_date: "2025-01-15", claim_date: "2025-01-20", claimed_area_ha: 3.5, claimed_loss_pct: 72, status: "submitted", source_ref: null },
  parcel: { id: "parcel-1", parcel_ref: "SYNTH-P-001", geometry: { type: "Polygon", coordinates: [[[75.7, 30.7], [75.703, 30.7], [75.703, 30.703], [75.7, 30.7]]] }, area_ha: 4, district: "Ludhiana", crop: "wheat", season: "rabi-2024-25", metadata: { synthetic: true } },
  assessment: { id: "assessment-1", assessed_at: "2025-02-01T00:00:00Z", score: 87.5, risk_band: "high", confidence: 91, component_scores: { isolation_forest: 92.31 }, cohort_percentile: 7.7, model_version: "isolation_forest_2025", flags: [{ code: "canopy_loss_not_observed", severity: "high", feature_values: { ndvi_drop: 0.02 }, threshold: { ndvi_drop_min: 0.2 }, explanation: "Stored canopy observations do not show the configured NDVI decline." }], feature_values: { isolation_forest: { feature_deviations: { area_ratio: { explanation: "Area ratio differs from the cohort median." } } } }, missing_inputs: [], scoring_version: "2024-25.2", config_hash: "b".repeat(64), input_hash: "a".repeat(64) },
  observations: [{ id: "observation-1", window_start: "2024-11-01", window_end: "2024-11-30", source: "sentinel2_fixture", composite_id: "fixture-2024-11", mean_ndvi: 0.72, valid_pixel_pct: 98.4, cloud_free_obs_count: 4, coverage_metadata: { fixture: true } }, { id: "observation-2", window_start: "2024-12-01", window_end: "2024-12-31", source: "sentinel2_fixture", composite_id: "fixture-2024-12", mean_ndvi: 0.68, valid_pixel_pct: 94.1, cloud_free_obs_count: 3, coverage_metadata: { fixture: true } }, { id: "observation-3", window_start: "2025-01-01", window_end: "2025-01-31", source: "sentinel2_fixture", composite_id: "fixture-2025-01", mean_ndvi: 0.31, valid_pixel_pct: 91.7, cloud_free_obs_count: 3, coverage_metadata: { fixture: true } }, { id: "observation-4", window_start: "2025-02-01", window_end: "2025-02-28", source: "sentinel2_pilot", composite_id: "pilot-2025-02", mean_ndvi: 0.16, valid_pixel_pct: 100, cloud_free_obs_count: 5, coverage_metadata: { collection: "COPERNICUS/S2_SR_HARMONIZED" } }], reviews: [], disclaimer: "Ranking for analyst review; not proof of fraud.",
};

describe("ClaimDetailPage", () => {
  it("loads the stored claim and fits the parcel map to its GeoJSON bounds", async () => {
    const fetchMock = vi.fn().mockImplementation((url: string) => new Response(JSON.stringify(url.includes("/auth/me") ? { id: "user-1", email: "analyst@example.test", role: "analyst" } : detail), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    localStorage.setItem("fieldproof.access_token", "jwt-token");
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<MemoryRouter initialEntries={["/claims/claim-1"]}><QueryClientProvider client={client}><AuthProvider><Routes><Route path="/claims/:claimId" element={<ClaimDetailPage />} /></Routes></AuthProvider></QueryClientProvider></MemoryRouter>);

    await waitFor(() => expect(screen.getByText("Stored claim evidence")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Download PDF" })).toBeInTheDocument();
    expect(screen.getByText("isolation forest")).toBeInTheDocument();
    expect(screen.getByText("Isolation Forest: top 7.7% most anomalous in cohort (isolation_forest_2025)")).toBeInTheDocument();
    expect(screen.getByText("Anomaly feature deviation explanations")).toBeInTheDocument();
    expect(screen.getByText("SYNTH-P-001")).toBeInTheDocument();
    expect(screen.getByText("Synthetic parcel shapes are illustrative and support the demo workflow.")).toBeInTheDocument();
    expect(screen.getByTestId("parcel-map")).toBeInTheDocument();
    expect(screen.getByTestId("ndvi-chart")).toBeInTheDocument();
    expect(screen.getByText("Recorded Sentinel-2 pilot")).toBeInTheDocument();
    expect(screen.getByText("0.31")).toBeInTheDocument();
    expect(screen.getByText("canopy loss not observed")).toBeInTheDocument();
    expect(screen.getByText("No review action has been recorded.")).toBeInTheDocument();
    expect(mapMock.mapInstance.fitBounds).toHaveBeenCalledWith(mapMock.bounds, expect.objectContaining({ padding: 48 }));
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/claims/claim-1", expect.anything());
  });

  it("shows insufficient data clearly when confidence is below the scoring threshold", async () => {
    const insufficientDetail = {
      ...detail,
      assessment: {
        ...detail.assessment,
        score: 69.1,
        risk_band: "insufficient_data",
        confidence: 0,
        feature_values: { ...detail.assessment.feature_values, insufficient_data_confidence_threshold: 50 },
      },
    };
    vi.stubGlobal("fetch", vi.fn().mockImplementation((url: string) => new Response(JSON.stringify(url.includes("/auth/me") ? { id: "user-1", email: "analyst@example.test", role: "analyst" } : insufficientDetail), { status: 200 })));
    localStorage.setItem("fieldproof.access_token", "jwt-token");
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<MemoryRouter initialEntries={["/claims/claim-1"]}><QueryClientProvider client={client}><AuthProvider><Routes><Route path="/claims/:claimId" element={<ClaimDetailPage />} /></Routes></AuthProvider></QueryClientProvider></MemoryRouter>);

    expect(await screen.findByRole("status")).toHaveTextContent("Insufficient data: confidence is below the configured 50% threshold.");
    expect(screen.getByText("insufficient data")).toBeInTheDocument();
  });

  it("records an analyst review against the displayed assessment", async () => {
    const user = userEvent.setup();
    const review = { id: "review-1", claim_id: "claim-1", assessment_id: "assessment-1", reviewer_id: "user-1", decision: "field_visit_required", notes: "Verify the parcel in person.", created_at: "2025-02-02T00:00:00Z" };
    let savedReview: typeof review | null = null;
    const fetchMock = vi.fn().mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.includes("/auth/me")) return new Response(JSON.stringify({ id: "user-1", email: "analyst@example.test", role: "analyst" }), { status: 200 });
      if (url.endsWith("/reviews") && init?.method === "POST") { savedReview = review; return new Response(JSON.stringify(review), { status: 201 }); }
      return new Response(JSON.stringify({ ...detail, reviews: savedReview ? [savedReview] : [] }), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);
    localStorage.setItem("fieldproof.access_token", "jwt-token");
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<MemoryRouter initialEntries={["/claims/claim-1"]}><QueryClientProvider client={client}><AuthProvider><Routes><Route path="/claims/:claimId" element={<ClaimDetailPage />} /></Routes></AuthProvider></QueryClientProvider></MemoryRouter>);

    await screen.findByText("Stored claim evidence");
    await user.selectOptions(screen.getByLabelText("Decision"), "field_visit_required");
    await user.type(screen.getByLabelText("Notes"), "Verify the parcel in person.");
    await user.click(screen.getByRole("button", { name: "Record review" }));

    await screen.findByText("Verify the parcel in person.");
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/claims/claim-1/reviews", expect.objectContaining({ method: "POST" }));
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/claims/claim-1/reviews", expect.objectContaining({ body: JSON.stringify({ assessment_id: "assessment-1", decision: "field_visit_required", notes: "Verify the parcel in person." }) }));
  });

  it("queues an assessment and refreshes the claim after the worker completes", async () => {
    const user = userEvent.setup();
    let completed = false;
    const fetchMock = vi.fn().mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.includes("/auth/me")) return new Response(JSON.stringify({ id: "user-1", email: "analyst@example.test", role: "analyst" }), { status: 200 });
      if (url.endsWith("/assessments") && init?.method === "POST") return new Response(JSON.stringify({ job_id: "job-1", status: "queued" }), { status: 202 });
      if (url === "/api/v1/jobs/job-1") { completed = true; return new Response(JSON.stringify({ id: "job-1", job_type: "claim_assessment", status: "succeeded", attempt: 1, error_summary: null, output_ref: { assessment_id: "assessment-1" } }), { status: 200 }); }
      return new Response(JSON.stringify(completed ? detail : { ...detail, assessment: null }), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);
    localStorage.setItem("fieldproof.access_token", "jwt-token");
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<MemoryRouter initialEntries={["/claims/claim-1"]}><QueryClientProvider client={client}><AuthProvider><Routes><Route path="/claims/:claimId" element={<ClaimDetailPage />} /></Routes></AuthProvider></QueryClientProvider></MemoryRouter>);

    await screen.findByText("No assessment has been recorded yet.");
    await user.click(screen.getByRole("button", { name: "Run assessment" }));
    await screen.findByText("Review flags");
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/claims/claim-1/assessments", expect.objectContaining({ method: "POST" }));
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/jobs/job-1", expect.anything());
  });
});
