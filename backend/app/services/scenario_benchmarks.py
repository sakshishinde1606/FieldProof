"""Offline synthetic fixtures evaluated by the production scorer."""

from __future__ import annotations

from math import ceil
from typing import Any

from app.services.scoring import canonical_hash, load_scoring_config, score_claim

COMPONENTS = ("claim_integrity", "canopy_loss_mismatch", "neighborhood_anomaly", "isolation_forest")
WEIGHT_KEYS = {"isolation_forest": "observation_quality_and_ml"}
ARCHETYPES = (
    "duplicate claim",
    "overclaimed acreage",
    "loss outside window",
    "healthy canopy after claimed total loss",
    "invalid date",
    "legitimate weather loss",
)


def scenario_inputs() -> list[dict[str, Any]]:
    """Fixed synthetic evidence; priority targets are independent of scoring."""
    cohort = [
        {"id": f"neighbor-{i:02}", "area_ratio": 0.9 + (i % 7) * 0.025, "claimed_loss_pct": 60 + i % 11}
        for i in range(40)
    ]
    scenarios = []
    for index, archetype in enumerate(ARCHETYPES):
        claim = {
            "id": f"synthetic-{index}",
            "loss_date": "2025-02-01",
            "claim_date": "2025-02-05",
            "claimed_area_ha": 4.0,
            "claimed_loss_pct": 80.0,
        }
        observations = [
            {
                "id": "baseline",
                "window_start": "2025-01-01",
                "window_end": "2025-01-15",
                "mean_ndvi": 0.75,
                "valid_pixel_pct": 95.0,
            },
            {
                "id": "post-loss",
                "window_start": "2025-02-05",
                "window_end": "2025-02-15",
                "mean_ndvi": 0.30,
                "valid_pixel_pct": 95.0,
            },
        ]
        duplicates = []
        if archetype == "duplicate claim":
            duplicates = [{"id": "other-claim", "loss_date": "2025-02-02"}]
        elif archetype == "overclaimed acreage":
            claim["claimed_area_ha"] = 7.0
        elif archetype == "loss outside window":
            claim["loss_date"] = "2025-03-01"
            claim["claim_date"] = "2025-03-05"
        elif archetype == "healthy canopy after claimed total loss":
            claim["claimed_loss_pct"] = 100.0
            observations[1]["mean_ndvi"] = 0.74
        elif archetype == "invalid date":
            # Valid ISO dates, but invalid chronology: claim filed before loss.
            claim["claim_date"] = "2025-01-01"
        scenarios.append(
            {
                "scenario_id": f"synthetic-{index}",
                "archetype": archetype,
                "review_priority": archetype != "legitimate weather loss",
                "inputs": {
                    "claim": claim,
                    "parcel": {"area_ha": 4.0},
                    "observations": observations,
                    "duplicate_claims": duplicates,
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
        "target_definition": "Five synthetic discrepancies require analyst verification; the weather-loss control does not. These are not fraud labels.",
        "interpretation_note": "Six fixtures and one control do not estimate operational performance. Top decile uses ceil(N/10); missing-data rate is the fraction with any unavailable component. Ablation removes one component and renormalizes the remaining weights.",
        "scoring_version": str(config["version"]),
        "config_hash": canonical_hash(config),
        "scenario_count": len(ranked),
        "review_priority_count": sum(item["review_priority"] for item in ranked),
        "missing_data_rate": round(sum(bool(item["missing_components"]) for item in ranked) / len(ranked), 4),
        "metrics": _metrics(ranked, k),
        "component_ablation": ablation,
        "scenarios": ranked,
    }
