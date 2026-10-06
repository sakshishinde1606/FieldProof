import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth";
import { ClaimQueuePage } from "./ClaimQueuePage";

const queue = { items: [{ id: "claim-1", policy_ref: "SYNTH-C-0001", parcel_id: "parcel-1", district: "Ludhiana", claimed_crop: "wheat", loss_date: "2025-01-15", claim_date: "2025-01-20", status: "submitted", latest_assessment: { id: "assessment-1", score: 87.5, risk_band: "high", confidence: 91, scoring_version: "v1", assessed_at: "2025-02-01T00:00:00Z" } }], next_cursor: "10" };
const benchmark = { result_type: "synthetic scenario results", disclaimer: "Ranking, not proof of fraud. These synthetic scenario results are not real-world fraud accuracy.", target_definition: "Synthetic review-priority archetypes are for analyst verification; they are not fraud labels.", interpretation_note: "Identical ablation metrics do not estimate operational performance.", scoring_version: "2024-25.2", scenario_count: 100, review_priority_count: 40, missing_data_rate: 0.2, metrics: { k: 3, precision_at_k: 1, recall_at_k: 0.075, top_decile_lift: 1.5 }, component_ablation: { claim_integrity: { k: 3, precision_at_k: 1, recall_at_k: 0.075, top_decile_lift: 1.5 } }, scenarios: [{ scenario_id: "synthetic-control", archetype: "legitimate weather loss", review_priority: false, score: 5, missing_components: [] }] };
function renderQueue() { localStorage.setItem("fieldproof.access_token", "jwt-token"); const client = new QueryClient({ defaultOptions: { queries: { retry: false } } }); return render(<MemoryRouter><QueryClientProvider client={client}><AuthProvider><ClaimQueuePage /></AuthProvider></QueryClientProvider></MemoryRouter>); }

describe("ClaimQueuePage", () => {
  it("loads ranked claims, benchmark metrics, and sends status and risk filters", async () => {
    const fetchMock = vi.fn().mockImplementation((url: string) => {
      const body = url.includes("/auth/me")
        ? { id: "user-1", email: "analyst@example.test", role: "analyst" }
        : url.includes("/benchmarks/scenarios") ? benchmark : queue;
      return new Response(JSON.stringify(body), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();
    renderQueue();

    await waitFor(() => expect(screen.getByText("SYNTH-C-0001")).toBeInTheDocument());
    expect(screen.getByText("87.5")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download CSV" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "SYNTH-C-0001" })).toHaveAttribute("href", "/claims/claim-1");
    expect(screen.getByRole("heading", { name: "Scenario benchmark" })).toBeInTheDocument();
    expect(screen.getByText("Satellite evidence in these scenarios is recorded fixture data, not live Sentinel-2.")).toBeInTheDocument();
    expect(screen.getByText("Precision@3")).toBeInTheDocument();
    expect(screen.getByText("7.5%")).toBeInTheDocument();
    expect(screen.getByText("legitimate weather loss")).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("Status"), "submitted");
    await user.selectOptions(screen.getByLabelText("Risk band"), "high");
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining("status=submitted"), expect.anything()));
    expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining("risk_band=high"), expect.anything());
  });
});
