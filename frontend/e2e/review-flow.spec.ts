import { expect, test } from "@playwright/test";

const claimId = "00000000-0000-4000-8000-000000000123";
const assessmentId = "00000000-0000-4000-8000-000000000456";

test("analyst signs in, opens a ranked claim, and records a field visit review", async ({ page }) => {
  let savedDecision = "";
  await page.route("**/api/v1/auth/token", async (route) => {
    await route.fulfill({ json: { access_token: "test-token", token_type: "bearer", expires_in: 3600 } });
  });
  await page.route("**/api/v1/auth/me", async (route) => {
    await route.fulfill({ json: { id: "analyst-1", email: "analyst@example.test", role: "analyst" } });
  });
  await page.route("**/api/v1/claims?**", async (route) => {
    await route.fulfill({ json: { items: [{
      id: claimId, policy_ref: "SYNTH-C-0001", parcel_id: "parcel-1", district: "Ludhiana",
      claimed_crop: "wheat", loss_date: "2025-02-01", claim_date: "2025-02-04", status: "submitted",
      latest_assessment: { id: assessmentId, score: 82, risk_band: "critical", confidence: 91, scoring_version: "2024-25.1", assessed_at: "2025-03-01T00:00:00Z" },
    }], next_cursor: null } });
  });
  await page.route("**/api/v1/benchmarks/scenarios", async (route) => {
    await route.fulfill({ json: {
      result_type: "synthetic scenario results",
      disclaimer: "Ranking, not proof of fraud. These synthetic scenario results are not real-world fraud accuracy.",
      target_definition: "Synthetic review-priority archetypes indicate discrepancies for analyst verification; they are not fraud labels.",
      interpretation_note: "Identical ablation metrics do not estimate operational performance.",
      scoring_version: "2024-25.1", scenario_count: 6, review_priority_count: 5, missing_data_rate: 0.3333,
      metrics: { k: 3, precision_at_k: 1, recall_at_k: 0.6, top_decile_lift: 1.2 }, component_ablation: {}, scenarios: [],
    } });
  });
  await page.route(`**/api/v1/claims/${claimId}`, async (route) => {
    await route.fulfill({ json: {
      claim: { id: claimId, policy_ref: "SYNTH-C-0001", parcel_id: "parcel-1", claimed_crop: "wheat", loss_date: "2025-02-01", claim_date: "2025-02-04", claimed_area_ha: 4, claimed_loss_pct: 90, status: "submitted", source_ref: null },
      parcel: { id: "parcel-1", parcel_ref: "SYNTH-P-001", geometry: { type: "Polygon", coordinates: [[[75.7,30.7],[75.71,30.7],[75.71,30.71],[75.7,30.71],[75.7,30.7]]] }, area_ha: 4, district: "Ludhiana", crop: "wheat", season: "rabi-2024-25" },
      assessment: { id: assessmentId, assessed_at: "2025-03-01T00:00:00Z", score: 82, risk_band: "critical", confidence: 91, component_scores: { claim_integrity: 82 }, flags: [{ code: "canopy_loss_not_observed", severity: "high", feature_values: {}, threshold: 0.2, explanation: "Stored canopy data does not show the reported decline." }], feature_values: {}, missing_inputs: [], scoring_version: "2024-25.1", config_hash: "config", input_hash: "input", cohort_percentile: null, model_version: null },
      observations: [],
      reviews: savedDecision ? [{ id: "review-1", claim_id: claimId, assessment_id: assessmentId, reviewer_id: "analyst-1", decision: savedDecision, notes: null, created_at: "2025-03-02T00:00:00Z" }] : [],
      disclaimer: "Ranking for analyst review; not proof of fraud.",
    } });
  });
  await page.route(`**/api/v1/claims/${claimId}/reviews`, async (route) => {
    const payload = route.request().postDataJSON() as { decision: string };
    savedDecision = payload.decision;
    await route.fulfill({ status: 201, json: { id: "review-1", claim_id: claimId, assessment_id: assessmentId, reviewer_id: "analyst-1", decision: savedDecision, notes: null, created_at: "2025-03-02T00:00:00Z" } });
  });

  await page.goto("/login");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Claim ranking queue" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Scenario benchmark" })).toBeVisible();
  await page.getByRole("link", { name: "SYNTH-C-0001" }).click();
  await expect(page.getByText("canopy loss not observed")).toBeVisible();
  await page.getByLabel("Decision").selectOption("field_visit_required");
  await page.getByRole("button", { name: "Record review" }).click();
  await expect.poll(() => savedDecision).toBe("field_visit_required");
  await expect(page.getByText("field visit required", { exact: true })).toBeVisible();
});
