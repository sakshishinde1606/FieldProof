# Synthetic scenario results

FieldProof is ranking, not proof of fraud. These results are not real-world fraud accuracy.

Run from backend/: python -m app.benchmark. No database or live GEE is needed. All 100 deterministic claims produced by `seed-demo` run through the production scorer, including its fixed-seed Isolation Forest and YAML thresholds. Satellite observations in these scenarios are recorded fixture data, not live Sentinel-2 responses. Results retain configuration and input hashes, component scores, confidence, missing inputs and flag codes.

The seeded archetypes are healthy canopy after claimed total loss, observed NDVI drop, legitimate weather loss and cloudy or missing data. They are synthetic review scenarios, never fraud labels.

With scoring version 2024-25.2 and K=3:

| Metric | Synthetic result |
|---|---:|
| Precision@3 | 1.00 |
| Recall@3 | 0.075 |
| Top-decile lift | 1.50 |
| Missing-data rate | 0.2000 |

Precision is the review-priority share of the first K results; recall is the share of all review-priority seeded claims retrieved. Top decile uses ceil(N/10), divided by the review-priority prevalence. Missing-data rate is the share with any unavailable active component. The 100-claim seeded mix contains 20 cloudy or missing-data claims.

| Removed component | Precision@3 | Recall@3 | Top-decile lift |
|---|---:|---:|---:|
| Claim integrity | 1.00 | 0.075 | 1.50 |
| Canopy loss mismatch | 0.00 | 0.000 | 0.00 |
| Neighborhood anomaly | 1.00 | 0.075 | 2.50 |
| Isolation Forest | 1.00 | 0.075 | 2.50 |

Ablation removes the selected component from each production result and renormalizes remaining available weights. The 100-claim seeded mix reports whether each component changes ranking; identical or weak metrics are still reported honestly and do not estimate operational performance. Threshold tuning, calibration and operational accuracy remain untested.

The queue dashboard reads the role-protected /api/v1/benchmarks/scenarios endpoint. Browser coverage mocks this response; it does not test a running database or worker. Install Chromium with npx playwright install chromium, then run npm run test:e2e in frontend/. To use installed Edge instead, set PLAYWRIGHT_CHANNEL=msedge in the environment.

## How to evaluate with real analysts

This benchmark checks repeatability and ranking behavior on synthetic scenarios only. It has no analyst judgments or verified claim outcomes and cannot establish operational accuracy. An operational evaluation would need a written analyst review protocol: define the cases and time period, specify what evidence analysts may see, set a consistent review rubric and outcome categories, and decide how disagreements are adjudicated. Analysts should record their review decisions and supporting outcomes for each case, with appropriate access controls and privacy safeguards. Compare ranking results against those recorded outcomes using predeclared metrics and a held-out or later time period; report coverage, missing outcomes, disagreement, and limitations. Do not interpret synthetic benchmark metrics as real-world fraud accuracy.
