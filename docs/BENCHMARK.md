# Synthetic scenario results

FieldProof is ranking, not proof of fraud. These results are not real-world fraud accuracy.

Run from backend/: python -m app.benchmark. No database or live GEE is needed. The six deterministic claim/parcel/observation fixtures run through the production scorer, including its fixed-seed Isolation Forest and YAML thresholds. Results retain configuration and input hashes, component scores, confidence, missing inputs and flag codes.

The synthetic review targets are five discrepancies for analyst verification: duplicate claim, overclaimed acreage, loss outside the stored observation window, healthy canopy after claimed total loss, and invalid date chronology (claim before loss). Legitimate weather loss is the control. These targets are scenario expectations, never fraud labels.

With scoring version 2024-25.1 and K=3:

| Metric | Synthetic result |
|---|---:|
| Precision@3 | 1.00 |
| Recall@3 | 0.60 |
| Top-decile lift | 1.20 |
| Missing-data rate | 0.1667 |

Precision is the review-priority share of the first K results; recall is the share of all review-priority fixtures retrieved. Top decile uses ceil(N/10) (one fixture here), divided by the review-priority prevalence (5/6). Missing-data rate is the share with any unavailable active component: the outside-window fixture lacks post-loss evidence, omits canopy scoring and has lower confidence.

| Removed component | Precision@3 | Recall@3 | Top-decile lift |
|---|---:|---:|---:|
| Claim integrity | 1.00 | 0.60 | 1.20 |
| Canopy loss mismatch | 1.00 | 0.60 | 1.20 |
| Neighborhood anomaly | 1.00 | 0.60 | 1.20 |
| Isolation Forest | 1.00 | 0.60 | 1.20 |

Ablation removes the selected component from each production result and renormalizes remaining available weights. The six-fixture mix with one control is too small to discriminate component usefulness: identical metrics do not estimate operational performance. Threshold tuning, calibration and operational accuracy remain untested.

The queue dashboard reads the role-protected /api/v1/benchmarks/scenarios endpoint. Browser coverage mocks this response; it does not test a running database or worker. Install Chromium with npx playwright install chromium, then run npm run test:e2e in frontend/. To use installed Edge instead, set PLAYWRIGHT_CHANNEL=msedge in the environment.
