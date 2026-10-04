"""Offline synthetic fixtures evaluated by the production scorer."""

from __future__ import annotations

from datetime import date, timedelta
from math import ceil
from typing import Any

from app.services.demo_fixtures import synthetic_parcel_archetype
from app.services.scoring import canonical_hash, load_scoring_config, score_claim

COMPONENTS = ("claim_integrity", "canopy_loss_mismatch", "neighborhood_anomaly", "isolation_forest")
WEIGHT_KEYS = {"isolation_forest": "observation_quality_and_ml"}
SEEDED_ARCHETYPES = (
    "healthy_canopy_after_claimed_total_loss",
    "observed_ndvi_drop",
    "legitimate_weather_loss",
    "cloudy_or_missing_data",
)


def scenario_inputs() -> list[dict[str, Any]]:
    """Build deterministic evidence for all 100 claims created by ``seed-demo``."""
    cohort = [
        {
            "id": f"synthetic-cohort-{i + 1:03d}",
            "area_ratio": 0.82 + (i // 40) * 0.06,
            "claimed_loss_pct": {0: 95.0, 1: 82.0, 2: 45.0, 3: 90.0}[i % 4],
        }
        for i in range(100)
    ]
    scenarios = []
    for index in range(100):
        parcel_number = index % 40 + 1
        slot = index // 40
        archetype = synthetic_parcel_archetype(parcel_number)
        loss_date = date(2025, 1, 10) + timedelta(days=20 * slot)
        claim = {
            "id": f"SYNTH-C-{index + 1:04d}",
            "loss_date": loss_date.isoformat(),
            "claim_date": (loss_date + timedelta(days=3)).isoformat(),
            "claimed_area_ha": round(4.0 * (0.82 + slot * 0.06), 2),
            "claimed_loss_pct": {
                "healthy_canopy_after_claimed_total_loss": 95.0,
                "observed_ndvi_drop": 82.0,
                "legitimate_weather_loss": 45.0,
                "cloudy_or_missing_data": 90.0,
            }[archetype],
        }
        if archetype == "cloudy_or_missing_data":
            observations = [
                {
                    "id": f"SYNTH-P-{parcel_number:03d}-cloudy-{month}",
                    "window_start": f"2024-{month:02d}-01",
                    "window_end": f"2024-{month:02d}-28",
                    "mean_ndvi": None,
                    "valid_pixel_pct": 20.0,
                }
                for month in (11, 12)
            ]
        else:
            post_ndvi = 0.74 if archetype == "healthy_canopy_after_claimed_total_loss" else 0.30
            observations = [
                {
                    "id": f"SYNTH-P-{parcel_number:03d}-baseline",
                    "window_start": "2024-12-01",
                    "window_end": "2024-12-31",
                    "mean_ndvi": 0.75,
                    "valid_pixel_pct": 95.0,
                },
                {
                    "id": f"SYNTH-P-{parcel_number:03d}-post-loss",
                    "window_start": loss_date.isoformat(),
                    "window_end": (loss_date + timedelta(days=10)).isoformat(),
                    "mean_ndvi": post_ndvi,
                    "valid_pixel_pct": 95.0,
                },
            ]
        scenarios.append(
            {
                "scenario_id": f"synthetic-claim-{index + 1:04d}",
                "archetype": archetype,
                "review_priority": archetype != "legitimate_weather_loss",
                "inputs": {
                    "claim": claim,
                    "parcel": {"area_ha": 4.0},
                    "observations": observations,
                    "duplicate_claims": [],
                    "neighborhood": cohort,
                    "isolation_cohort": cohort,
                },
            }
        )
    return scenarios


def _rank(scenarios: list[dict[str, Any]], weights: dict[str, float], excluded: str | None = None):
    ranked = []
    for item in scenarios:
        available = {name: weights[name] for name in item["components"] if name != excluded}
        total = sum(available.values())
        score = sum(item["components"][name] * weight for name, weight in available.items()) / total
        ranked.append({**item, "score": round(score, 2)})
    return sorted(ranked, key=lambda item: (-item["score"], item["scenario_id"]))


def _metrics(ranked: list[dict[str, Any]], k: int) -> dict[str, float | int]:
    priority_count = sum(item["review_priority"] for item in ranked)
    selected = ranked[:k]
    hits = sum(item["review_priority"] for item in selected)
    decile = ranked[: max(1, ceil(len(ranked) / 10))]
    prevalence = priority_count / len(ranked)
    return {
        "k": len(selected),
        "precision_at_k": round(hits / len(selected), 4),
        "recall_at_k": round(hits / priority_count, 4),
        "top_decile_lift": round(sum(item["review_priority"] for item in decile) / len(decile) / prevalence, 4),
    }


def benchmark_scenarios(k: int = 3) -> dict[str, Any]:
    """Evaluate stored synthetic inputs, then ablate one score component at a time."""
    if k < 1:
        raise ValueError("k must be positive")
    config = load_scoring_config()
    weights = {name: float(config["weights"][WEIGHT_KEYS.get(name, name)]) for name in COMPONENTS}
    weights["isolation_forest"] = min(weights["isolation_forest"], config["isolation_forest"]["max_total_weight"])
    evaluated = []
    for scenario in scenario_inputs():
        result = score_claim(**scenario["inputs"], config=config)
        evaluated.append(
            {
                "scenario_id": scenario["scenario_id"],
                "archetype": scenario["archetype"],
                "review_priority": scenario["review_priority"],
                "score": result.score,
                "components": result.component_scores,
                "confidence": result.confidence,
                "input_hash": result.input_hash,
                "missing_components": [name for name in COMPONENTS if name not in result.component_scores],
                "missing_inputs": result.missing_inputs,
                "flag_codes": [flag["code"] for flag in result.flags],
            }
        )
    ranked = sorted(evaluated, key=lambda item: (-item["score"], item["scenario_id"]))
    ablation = {name: _metrics(_rank(evaluated, weights, excluded=name), k) for name in COMPONENTS}
    return {
        "result_type": "synthetic scenario results",
        "disclaimer": "Ranking, not proof of fraud. These synthetic scenario results are not real-world fraud accuracy.",
        "target_definition": "Seeded archetypes requiring analyst verification are compared with the legitimate-weather-loss control. These are not fraud labels.",
        "interpretation_note": "The report evaluates all 100 deterministic claims produced by seed-demo, grouped by seeded archetype. Top decile uses ceil(N/10); missing-data rate is the fraction with any unavailable component. Ablation removes one component and renormalizes the remaining weights. Results do not estimate operational performance.",
        "scoring_version": str(config["version"]),
        "config_hash": canonical_hash(config),
        "scenario_count": len(ranked),
        "archetype_counts": {
            archetype: sum(item["archetype"] == archetype for item in ranked) for archetype in SEEDED_ARCHETYPES
        },
        "review_priority_count": sum(item["review_priority"] for item in ranked),
        "missing_data_rate": round(sum(bool(item["missing_components"]) for item in ranked) / len(ranked), 4),
        "metrics": _metrics(ranked, k),
        "component_ablation": ablation,
        "scenarios": ranked,
    }
