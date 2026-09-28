import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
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
  parcel: { id: "parcel-1", parcel_ref: "SYNTH-P-001", geometry: { type: "Polygon", coordinates: [[[75.7, 30.7], [75.703, 30.7], [75.703, 30.703], [75.7, 30.7]]] }, area_ha: 4, district: "Ludhiana", crop: "wheat", season: "rabi-2024-25" },
  assessment: { id: "assessment-1", assessed_at: "2025-02-01T00:00:00Z", score: 87.5, risk_band: "high", confidence: 91, component_scores: {}, flags: [], feature_values: {}, missing_inputs: [], scoring_version: "v1", input_hash: "a".repeat(64) },
  observations: [{ id: "observation-1", window_start: "2024-11-01", window_end: "2024-11-30", source: "sentinel2_fixture", composite_id: "fixture-2024-11", mean_ndvi: 0.72, valid_pixel_pct: 98.4, cloud_free_obs_count: 4, coverage_metadata: { fixture: true } }, { id: "observation-2", window_start: "2024-12-01", window_end: "2024-12-31", source: "sentinel2_fixture", composite_id: "fixture-2024-12", mean_ndvi: 0.68, valid_pixel_pct: 94.1, cloud_free_obs_count: 3, coverage_metadata: { fixture: true } }, { id: "observation-3", window_start: "2025-01-01", window_end: "2025-01-31", source: "sentinel2_fixture", composite_id: "fixture-2025-01", mean_ndvi: 0.31, valid_pixel_pct: 91.7, cloud_free_obs_count: 3, coverage_metadata: { fixture: true } }], disclaimer: "Ranking for analyst review; not proof of fraud.",
};

describe("ClaimDetailPage", () => {
  it("loads the stored claim and fits the parcel map to its GeoJSON bounds", async () => {
    const fetchMock = vi.fn().mockImplementation((url: string) => new Response(JSON.stringify(url.includes("/auth/me") ? { id: "user-1", email: "analyst@example.test", role: "analyst" } : detail), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    localStorage.setItem("fieldproof.access_token", "jwt-token");
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<MemoryRouter initialEntries={["/claims/claim-1"]}><QueryClientProvider client={client}><AuthProvider><Routes><Route path="/claims/:claimId" element={<ClaimDetailPage />} /></Routes></AuthProvider></QueryClientProvider></MemoryRouter>);

    await waitFor(() => expect(screen.getByText("Stored claim evidence")).toBeInTheDocument());
    expect(screen.getByText("SYNTH-P-001")).toBeInTheDocument();
    expect(screen.getByText("Synthetic parcel shapes are illustrative and support the demo workflow.")).toBeInTheDocument();
    expect(screen.getByTestId("parcel-map")).toBeInTheDocument();
    expect(screen.getByTestId("ndvi-chart")).toBeInTheDocument();
    expect(screen.getByText("0.31")).toBeInTheDocument();
    expect(mapMock.mapInstance.fitBounds).toHaveBeenCalledWith(mapMock.bounds, expect.objectContaining({ padding: 48 }));
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/claims/claim-1", expect.anything());
  });
});
