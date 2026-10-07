# Scoring Design

## Interpretation
The 0â€“100 score ranks claims for human verification: ranking, not proof of fraud, and not an indemnity decision. Show evidence, uncertainty, flags, confidence, scoring version and input hash. Do not fabricate fraud labels.

## Configured and active components
The YAML weights sum to 100%, but the current scorer has four active numeric components. Claim integrity is 25%, canopy-loss mismatch is 25%, neighborhood anomaly is 15%, and the bounded Isolation Forest uses the 18% `observation_quality_and_ml` allocation. The 17% `loss_persistence` allocation is reserved in the configuration and is not an active component in this frozen slice. Available active weights are renormalized; unavailable components never contribute zero risk. Observation quality affects confidence and component availability rather than adding a separate numeric risk score.
1. Claim integrity (25%): duplicate/overlapping claims, impossible chronology, claimed area versus parcel area. Explain each signal; duplication alone is a review signal.
2. Canopy-loss mismatch (25%): claimed loss date versus NDVI change relative to the parcel's own pre-loss baseline, subject to coverage/window minimums.
3. Neighborhood anomaly (15%): comparison to nearby same-crop/season parcels with minimum cohort size and compatible target features.
4. Isolation Forest (up to 18%): fixed-seed model over `area_ratio` and `claimed_loss_pct`, with cohort percentile and per-feature deviation context. It uses no fraud labels.

## Missing data and Isolation Forest
Each component returns normalized 0â€“100 value, flags, inputs and availability. Exclude unavailable component weights and renormalize; never substitute zero for a missing target or cohort feature. Expose available-weight fraction and confidence. Below the YAML `insufficient_data_confidence_threshold`, assign the `insufficient_data` band and capped confidence; the numeric score remains visible for context. The threshold is 50% in scoring version 2024-25.2. Persist exact feature values/units/null state, observation IDs, config/model versions, cohort definition and canonical input hash; same inputs/version must replay identically.

Fit Isolation Forest on robustly scaled engineered cohort features with fixed seed and recorded library/model/artifact version. Map the decision score to a lower-tail cohort percentile; lower scores are more anomalous, so a 7.7% cohort percentile is described as the top 7.7% most anomalous. The displayed anomaly component is 100 minus that percentile. Explain using signed deviations from cohort median and robust spread (e.g. MAD), labeled as context, not causal attribution. Below minimum cohort size mark unavailable and renormalize. Exclude claimant IDs.

## YAML example
```yaml
version: "2024-25.2"
score_range: [0, 100]
risk_bands:
  low: [0, 24.99]
  medium: [25, 49.99]
  high: [50, 74.99]
  critical: [75, 100]
minimums:
  valid_pixel_pct: 50
  neighborhood_cohort: 8
  isolation_forest_cohort: 30
weights:
  claim_integrity: 0.25
  canopy_loss_mismatch: 0.25
  loss_persistence: 0.17
  neighborhood_anomaly: 0.15
  observation_quality_and_ml: 0.18
isolation_forest:
  enabled: true
  max_total_weight: 0.18
  contamination: 0.05
  random_state: 2025
  features: [ndvi_drop, recovery_rate, neighborhood_residual, area_ratio]
windows:
  baseline_days: 45
  post_loss_days: 60
rules:
  area_mismatch_ratio: 1.15
  duplicate_overlap_threshold: 0.80
  meaningful_ndvi_drop: 0.20
  duplicate_loss_window_days: 14
  severe_claimed_loss_pct: 60
  minimum_observation_count: 2
  chronology_grace_days: 0
  points: {area_mismatch: 55, chronology: 45, nearby_duplicate: 35}
missing_data:
  available_weight_renormalize: true
  minimum_available_weight: 0.50
  confidence_cap_when_insufficient: 30
  insufficient_data_confidence_threshold: 50
```

Values are illustrative pending scenario tuning. Validate keys/ranges, weight sum, band bounds, immutable versioning and anomaly cap. Store exact config version/hash on each assessment.

## Day 12 implemented rules
The first deterministic scorer implements the claim-integrity and canopy-loss components. Integrity flags cover claimed area above the parcel tolerance, a claim date earlier than the loss date, and another claim on the same parcel within the configured date window. The duplicate signal is explicitly described as a review signal. Canopy mismatch compares the mean NDVI of quality-qualified observations before and after the reported loss date; a substantial claimed loss with a decline below the configured threshold creates an explainable flag. Each flag stores its feature values, YAML threshold, and plain-language explanation.

Only available component weights enter the normalized score. Low coverage or missing baseline/post-loss observations make canopy scoring unavailable and lower confidence; they do not create a risk contribution. Configuration and canonical input snapshots receive SHA-256 hashes. Loss persistence remains reserved but unimplemented in this slice. Live Earth Engine ingestion exists as an opt-in adapter path; the demo and CI use recorded fixture data.
Neighborhood comparisons use other claims within the configured 10 km parcel radius. The cohort count and minimum are stored in assessment features. The component is omitted when the cohort is sparse; that unavailable weight lowers confidence.

Isolation Forest uses the YAML-selected area ratio and claimed loss percentage with the fixed random seed. Assessments persist the model version, lower-tail cohort percentile, cohort size and normalized deviation explanations for each input feature. The component stays unavailable below the configured cohort minimum. Benchmark archetypes are synthetic scenario results, not fraud labels or measures of real-world fraud performance.

## Missing-evidence follow-up

Neighborhood scoring requires enough complete nearby rows and a real target area ratio. Isolation Forest requires a complete cohort and all configured target features. Missing values are not replaced with zero; unavailable components are omitted before weight renormalization. Confidence below the configured threshold produces `insufficient_data`, even when claim-derived components have valid numeric scores.

Demo fixture observations cover every seeded synthetic parcel. The deterministic profiles include healthy canopy after claimed total loss, an observed NDVI drop, legitimate weather loss, and cloudy or missing evidence. These are synthetic review scenarios, not fraud labels.

## Known gaps

`loss_persistence` has a 17% allocation in `scoring_v1.yaml`, but no loss-persistence scorer is implemented. That 17% is not assigned to another component: the scorer omits the unavailable allocation, then renormalizes the weights of the available implemented components. Isolation Forest continues to use its separate configured 18% `observation_quality_and_ml` allocation. As a result, the effective contribution of active components can be larger than their raw YAML weights.

Possible approaches for a later scoring version are:

1. Implement a distinct persistence measure from adequate post-loss observations, such as whether vegetation decline persists or recovers over the configured follow-up window, with explicit quality and missing-data rules.
2. Keep the component unavailable until evidence and validation are sufficient, then add it with a new immutable scoring version and report its effective weight.
3. Remove the reserved allocation in a new scoring version and explicitly redistribute it among validated components, with benchmark and analyst review before adoption.

These are design options only. The current scorer and YAML remain unchanged, and no persistence signal is implied by the current score.
