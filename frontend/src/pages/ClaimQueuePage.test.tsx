import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth";
import { ClaimQueuePage } from "./ClaimQueuePage";

const response = { items: [{ id: "claim-1", policy_ref: "SYNTH-C-0001", parcel_id: "parcel-1", district: "Ludhiana", claimed_crop: "wheat", loss_date: "2025-01-15", claim_date: "2025-01-20", status: "submitted", latest_assessment: { id: "assessment-1", score: 87.5, risk_band: "high", confidence: 91, scoring_version: "v1", assessed_at: "2025-02-01T00:00:00Z" } }], next_cursor: "10" };
function renderQueue() { localStorage.setItem("fieldproof.access_token", "jwt-token"); const client = new QueryClient({ defaultOptions: { queries: { retry: false } } }); return render(<MemoryRouter><QueryClientProvider client={client}><AuthProvider><ClaimQueuePage /></AuthProvider></QueryClientProvider></MemoryRouter>); }
describe("ClaimQueuePage", () => {
  it("loads ranked claims and sends status and risk filters", async () => {
    const fetchMock = vi.fn().mockImplementation((url: string) => new Response(JSON.stringify(url.includes("/auth/me") ? { id: "user-1", email: "analyst@example.test", role: "analyst" } : response), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock); const user = userEvent.setup(); renderQueue();
    await waitFor(() => expect(screen.getByText("SYNTH-C-0001")).toBeInTheDocument()); expect(screen.getByText("87.5")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download CSV" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "SYNTH-C-0001" })).toHaveAttribute("href", "/claims/claim-1");
    await user.selectOptions(screen.getByLabelText("Status"), "submitted"); await user.selectOptions(screen.getByLabelText("Risk band"), "high");
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining("status=submitted"), expect.anything())); expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining("risk_band=high"), expect.anything());
  });
});
