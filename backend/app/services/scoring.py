"""Deterministic, YAML-driven claim integrity and canopy scoring."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml

CONFIG_PATH = Path(__file__).resolve().parents[1] / "scoring_v1.yaml"


@dataclass(frozen=True)
class ScoringResult:
    score: float
    risk_band: str
    confidence: float
    component_scores: dict[str, float]
    flags: list[dict[str, Any]]
    feature_values: dict[str, Any]
    missing_inputs: list[str]
    scoring_version: str
    config_hash: str
    input_hash: str
    cohort_percentile: float | None = None
    model_version: str | None = None


def load_scoring_config(path: Path = CONFIG_PATH) -> dict[str, Any]:
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(config, dict) or not config.get("version"):
        raise ValueError("Scoring configuration must define a version")
    weights = config.get("weights", {})
    if not weights or any(float(weight) < 0 for weight in weights.values()):
        raise ValueError("Scoring weights must be non-negative")
    if abs(sum(map(float, weights.values())) - 1.0) > 1e-9:
        raise ValueError("Scoring weights must sum to 1")
    return config


def canonical_hash(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()
    return hashlib.sha256(encoded).hexdigest()


def _flag(
    code: str, feature_values: dict[str, Any], threshold: Any, explanation: str, severity: str = "medium"
) -> dict[str, Any]:
    return {
        "code": code,
        "severity": severity,
        "feature_values": feature_values,
        "threshold": threshold,
        "explanation": explanation,
    }


def score_claim(
    claim: dict[str, Any],
    parcel: dict[str, Any],
    observations: list[dict[str, Any]],
    *,
    duplicate_claims: list[dict[str, Any]] | None = None,
    neighborhood: list[dict[str, Any]] | None = None,
    isolation_cohort: list[dict[str, Any]] | None = None,
    config: dict[str, Any] | None = None,
) -> ScoringResult:
    config = config or load_scoring_config()
    duplicate_claims = duplicate_claims or []
    neighborhood = neighborhood or []
    isolation_cohort = isolation_cohort or []
    rules = config["rules"]
    minimums = config["minimums"]
    weights = config["weights"]
    loss_date = (
        date.fromisoformat(str(claim["loss_date"])) if isinstance(claim["loss_date"], str) else claim["loss_date"]
    )
    claim_date = (
        date.fromisoformat(str(claim["claim_date"])) if isinstance(claim["claim_date"], str) else claim["claim_date"]
    )
    claimed_area = float(claim["claimed_area_ha"])
    parcel_area = float(parcel["area_ha"])
    area_ratio = claimed_area / parcel_area if parcel_area > 0 else None
    chronology_days = (loss_date - claim_date).days
    duplicate_matches = [
        item
        for item in duplicate_claims
        if item.get("id") != claim.get("id")
        and abs(
            (date.fromisoformat(str(item["loss_date"])) if isinstance(item["loss_date"], str) else item["loss_date"])
            - loss_date
        ).days
        <= int(rules["duplicate_loss_window_days"])
    ]
    integrity_features = {
        "claimed_area_ha": claimed_area,
        "parcel_area_ha": parcel_area,
        "area_ratio": area_ratio,
        "claim_date": claim_date.isoformat(),
        "loss_date": loss_date.isoformat(),
        "claim_before_loss_days": chronology_days,
        "nearby_same_parcel_claim_count": len(duplicate_matches),
    }
    flags: list[dict[str, Any]] = []
    integrity_score = 0.0
    if area_ratio is not None and area_ratio > float(rules["area_mismatch_ratio"]):
        integrity_score += float(rules["points"]["area_mismatch"])
        flags.append(
            _flag(
                "claimed_area_exceeds_parcel",
                {"area_ratio": area_ratio, "claimed_area_ha": claimed_area, "parcel_area_ha": parcel_area},
                rules["area_mismatch_ratio"],
                "The claimed area is larger than the parcel by more than the configured tolerance. Verify the area records.",
                "high",
            )
        )
    if chronology_days > int(rules["chronology_grace_days"]):
        integrity_score += float(rules["points"]["chronology"])
        flags.append(
            _flag(
                "claim_precedes_loss",
                {"claim_before_loss_days": chronology_days},
                rules["chronology_grace_days"],
                "The claim date is earlier than the reported loss date. Check the recorded dates.",
                "high",
            )
        )
    if duplicate_matches:
        integrity_score += float(rules["points"]["nearby_duplicate"])
        flags.append(
            _flag(
                "nearby_same_parcel_claim",
                {
                    "matching_claim_count": len(duplicate_matches),
                    "claim_ids": sorted(str(item.get("id", "")) for item in duplicate_matches),
                },
                rules["duplicate_loss_window_days"],
                "Another claim for this parcel has a nearby loss date. This is a review signal and may reflect a valid separate claim.",
            )
        )
    integrity_score = min(integrity_score, 100.0)

    usable = [
        item
        for item in observations
        if item.get("mean_ndvi") is not None
        and item.get("valid_pixel_pct") is not None
        and float(item["valid_pixel_pct"]) >= float(minimums["valid_pixel_pct"])
    ]
    usable.sort(key=lambda item: (str(item["window_start"]), str(item["window_end"]), str(item.get("id", ""))))
    before = [
        item
        for item in usable
        if (date.fromisoformat(str(item["window_end"])) if isinstance(item["window_end"], str) else item["window_end"])
        < loss_date
    ]
    after = [
        item
        for item in usable
        if (
            date.fromisoformat(str(item["window_start"]))
            if isinstance(item["window_start"], str)
            else item["window_start"]
        )
        >= loss_date
    ]
    canopy_features: dict[str, Any] = {
        "usable_observation_count": len(usable),
        "valid_pixel_pct_values": [float(item["valid_pixel_pct"]) for item in usable],
        "baseline_observation_ids": [str(item.get("id", "")) for item in before],
        "post_loss_observation_ids": [str(item.get("id", "")) for item in after],
        "claimed_loss_pct": float(claim["claimed_loss_pct"]),
    }
    canopy_score: float | None = None
    missing_inputs: list[str] = []
    if len(usable) < int(rules["minimum_observation_count"]):
        missing_inputs.append("insufficient_quality_observations")
    elif not before:
        missing_inputs.append("missing_pre_loss_baseline")
    elif not after:
        missing_inputs.append("missing_post_loss_observation")
    else:
        baseline = sum(float(item["mean_ndvi"]) for item in before) / len(before)
        post_loss = sum(float(item["mean_ndvi"]) for item in after) / len(after)
        ndvi_drop = baseline - post_loss
        canopy_features.update(
            {"baseline_mean_ndvi": baseline, "post_loss_mean_ndvi": post_loss, "ndvi_drop": ndvi_drop}
        )
        canopy_score = 0.0
        if float(claim["claimed_loss_pct"]) >= float(rules["severe_claimed_loss_pct"]):
            canopy_score = min(
                100.0,
                max(
                    0.0,
                    (float(rules["meaningful_ndvi_drop"]) - ndvi_drop) / float(rules["meaningful_ndvi_drop"]) * 100.0,
                ),
            )
        if float(claim["claimed_loss_pct"]) >= float(rules["severe_claimed_loss_pct"]) and ndvi_drop < float(
            rules["meaningful_ndvi_drop"]
        ):
            flags.append(
                _flag(
                    "canopy_loss_not_observed",
                    {
                        "claimed_loss_pct": float(claim["claimed_loss_pct"]),
                        "ndvi_drop": ndvi_drop,
                        "baseline_mean_ndvi": baseline,
                        "post_loss_mean_ndvi": post_loss,
                    },
                    {
                        "claimed_loss_pct_min": rules["severe_claimed_loss_pct"],
                        "ndvi_drop_min": rules["meaningful_ndvi_drop"],
                    },
                    "The claimed loss is substantial, but stored canopy observations do not show the configured NDVI decline. Review imagery and field evidence.",
                    "high",
                )
            )

    component_scores: dict[str, float] = {"claim_integrity": integrity_score}
    available_weights = {"claim_integrity": float(weights["claim_integrity"])}
    if canopy_score is not None:
        component_scores["canopy_loss_mismatch"] = canopy_score
        available_weights["canopy_loss_mismatch"] = float(weights["canopy_loss_mismatch"])
    else:
        missing_inputs.extend(
            ["canopy_loss_mismatch", *[key for key in canopy_features if key.endswith("observation")]]
        )
    neighborhood_minimum = int(minimums["neighborhood_cohort"])
    complete_neighborhood = [
        item for item in neighborhood if item.get("claimed_loss_pct") is not None and item.get("area_ratio") is not None
    ]
    neighborhood_features: dict[str, Any] = {
        "status": "unavailable",
        "neighbor_count": len(complete_neighborhood),
        "minimum_neighbor_count": neighborhood_minimum,
    }
    if len(complete_neighborhood) >= neighborhood_minimum and area_ratio is not None:
        cohort_losses = sorted(float(item["claimed_loss_pct"]) for item in complete_neighborhood)
        cohort_areas = sorted(float(item["area_ratio"]) for item in complete_neighborhood)
        median_loss = cohort_losses[len(cohort_losses) // 2]
        median_area = cohort_areas[len(cohort_areas) // 2]
        loss_deviation = abs(float(claim["claimed_loss_pct"]) - median_loss)
        area_deviation = abs(area_ratio - median_area)
        threshold = float(config.get("neighborhood", {}).get("deviation_threshold", 25))
        neighborhood_features = {
            "status": "available",
            "neighbor_count": len(complete_neighborhood),
            "minimum_neighbor_count": neighborhood_minimum,
            "cohort_median_loss_pct": median_loss,
            "cohort_median_area_ratio": median_area,
            "loss_deviation_pct_points": loss_deviation,
            "area_ratio_deviation": area_deviation,
        }
        neighborhood_score = min(100.0, max(loss_deviation / threshold, area_deviation / 0.5) * 100.0)
        component_scores["neighborhood_anomaly"] = neighborhood_score
        available_weights["neighborhood_anomaly"] = float(weights["neighborhood_anomaly"])
        if loss_deviation >= threshold:
            flags.append(
                _flag(
                    "neighborhood_loss_deviation",
                    neighborhood_features,
                    threshold,
                    "The claimed loss differs from nearby parcel claims by more than the configured comparison threshold. Review local evidence.",
                )
            )
    elif len(complete_neighborhood) < neighborhood_minimum:
        missing_inputs.append("neighborhood_cohort_below_minimum")
    else:
        missing_inputs.append("neighborhood_target_features_unavailable")

    isolation = config["isolation_forest"]
    isolation_features = list(isolation["features"])
    complete_cohort = [
        item for item in isolation_cohort if all(item.get(feature) is not None for feature in isolation_features)
    ]
    anomaly_component: float | None = None
    cohort_percentile: float | None = None
    anomaly_details: dict[str, Any] = {
        "status": "unavailable",
        "cohort_count": len(complete_cohort),
        "minimum_cohort_count": int(minimums["isolation_forest_cohort"]),
        "features": isolation_features,
    }
    if isolation.get("enabled") and len(complete_cohort) >= int(minimums["isolation_forest_cohort"]):
        from sklearn.ensemble import IsolationForest

        target_features = {
            "area_ratio": area_ratio,
            "claimed_loss_pct": float(claim["claimed_loss_pct"]),
        }
        if all(target_features.get(feature) is not None for feature in isolation_features):
            matrix = [[float(item[feature]) for feature in isolation_features] for item in complete_cohort]
            target = [float(target_features[feature]) for feature in isolation_features]
            detector = IsolationForest(
                contamination=float(isolation["contamination"]),
                random_state=int(isolation["random_state"]),
            ).fit(matrix)
            scores = [float(value) for value in detector.decision_function(matrix)]
            target_score = float(detector.decision_function([target])[0])
            cohort_percentile = round(100.0 * sum(score <= target_score for score in scores) / len(scores), 2)
            anomaly_component = round(100.0 - cohort_percentile, 2)
            deviations = {}
            for index, feature in enumerate(isolation_features):
                values = [row[index] for row in matrix]
                center = sorted(values)[len(values) // 2]
                spread = max(max(values) - min(values), 1e-9)
                deviations[feature] = {
                    "value": target[index],
                    "cohort_median": center,
                    "normalized_deviation": round(abs(target[index] - center) / spread, 4),
                    "explanation": (
                        f"{feature.replace('_', ' ')} is {abs(target[index] - center):.3f} from the nearby cohort median "
                        f"of {center:.3f}."
                    ),
                }
            anomaly_details = {
                "status": "available",
                "cohort_count": len(complete_cohort),
                "minimum_cohort_count": int(minimums["isolation_forest_cohort"]),
                "features": isolation_features,
                "anomaly_percentile": cohort_percentile,
                "feature_deviations": deviations,
                "random_state": int(isolation["random_state"]),
            }
            component_scores["isolation_forest"] = anomaly_component
            available_weights["isolation_forest"] = min(
                float(isolation["max_total_weight"]), float(weights["observation_quality_and_ml"])
            )
    if anomaly_component is None:
        missing_reason = (
            "isolation_forest_target_features_unavailable"
            if len(complete_cohort) >= int(minimums["isolation_forest_cohort"])
            else "isolation_forest_cohort_unavailable"
        )
        missing_inputs.append(missing_reason)
    weight_sum = sum(available_weights.values())
    score = (
        sum(component_scores[key] * weight for key, weight in available_weights.items()) / weight_sum
        if weight_sum
        else 0.0
    )
    unavailable_component_weight = sum(float(weight) for key, weight in weights.items() if key not in available_weights)
    available_fraction = sum(available_weights.values()) / sum(map(float, weights.values()))
    mean_coverage = (sum(float(item["valid_pixel_pct"]) for item in usable) / len(usable)) if usable else 0.0
    confidence = min(100.0, available_fraction * mean_coverage)
    if available_fraction < float(config["missing_data"]["minimum_available_weight"]):
        confidence = min(confidence, float(config["missing_data"]["confidence_cap_when_insufficient"]))
    insufficient_threshold = float(config["missing_data"]["insufficient_data_confidence_threshold"])
    band = (
        "insufficient_data"
        if confidence < insufficient_threshold
        else next(
            name for name, bounds in config["risk_bands"].items() if float(bounds[0]) <= score <= float(bounds[1])
        )
    )
    feature_values = {
        "claim_integrity": integrity_features,
        "canopy_loss_mismatch": canopy_features,
        "neighborhood_anomaly": neighborhood_features,
        "isolation_forest": anomaly_details,
        "available_weight_fraction": available_fraction,
        "unavailable_component_weight": unavailable_component_weight,
        "mean_valid_pixel_pct": mean_coverage,
        "insufficient_data_confidence_threshold": insufficient_threshold,
    }
    config_hash = canonical_hash(config)
    input_snapshot = {
        "claim": claim,
        "parcel": parcel,
        "observations": sorted(
            observations,
            key=lambda item: (str(item.get("window_start")), str(item.get("window_end")), str(item.get("id", ""))),
        ),
        "duplicate_claims": sorted(duplicate_claims, key=lambda item: str(item.get("id", ""))),
        "neighborhood": sorted(neighborhood, key=lambda item: str(item.get("id", ""))),
        "isolation_cohort": sorted(isolation_cohort, key=lambda item: str(item.get("id", ""))),
    }
    return ScoringResult(
        round(score, 2),
        band,
        round(confidence, 2),
        {key: round(value, 2) for key, value in component_scores.items()},
        flags,
        feature_values,
        sorted(set(missing_inputs)),
        str(config["version"]),
        config_hash,
        canonical_hash(input_snapshot),
        cohort_percentile,
        "isolation_forest_2025" if cohort_percentile is not None else None,
    )
