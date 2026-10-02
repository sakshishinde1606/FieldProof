"""Deterministic ranking metrics over synthetic review scenarios."""

from __future__ import annotations

from math import ceil
from typing import Any

from app.services.scoring import load_scoring_config

COMPONENTS = ("claim_integrity", "canopy_loss_mismatch", "neighborhood_anomaly", "isolation_forest")
_CONFIG = load_scoring_config()
_ISOLATION_WEIGHT = min(
    float(_CONFIG["isolation_forest"]["max_total_weight"]), float(_CONFIG["weights"]["observation_quality_and_ml"])
)
WEIGHTS = {
    "claim_integrity": float(_CONFIG["weights"]["claim_integrity"]),
    "canopy_loss_mismatch": float(_CONFIG["weights"]["canopy_loss_mismatch"]),
    "neighborhood_anomaly": float(_CONFIG["weights"]["neighborhood_anomaly"]),
    "isolation_forest": _ISOLATION_WEIGHT,
}

# Values are synthetic component scores on the scorer's 0-100 range. A missing
# component is unavailable evidence, so its weight is removed and the remainder
# is renormalized for that scenario. Review priority is not a fraud label.
SCENARIO_ARCHETYPES: tuple[dict[str, Any], ...] = (
    {
        "scenario_id": "synthetic-duplicate-claim",
        "archetype": "duplicate claim",
        "review_priority": True,
        "components": {
            "claim_integrity": 95,
            "canopy_loss_mismatch": 40,
            "neighborhood_anomaly": 55,
            "isolation_forest": 90,
        },
    },
    {
        "scenario_id": "synthetic-overclaimed-acreage",
        "archetype": "overclaimed acreage",
        "review_priority": True,
        "components": {
            "claim_integrity": 100,
            "canopy_loss_mismatch": 20,
            "neighborhood_anomaly": 75,
            "isolation_forest": 90,
        },
    },
    {
        "scenario_id": "synthetic-loss-outside-window",
        "archetype": "loss outside window",
        "review_priority": True,
        "components": {
            "claim_integrity": 90,
            "canopy_loss_mismatch": None,
            "neighborhood_anomaly": 35,
            "isolation_forest": 65,
        },
    },
    {
        "scenario_id": "synthetic-healthy-canopy-total-loss",
        "archetype": "healthy canopy after claimed total loss",
        "review_priority": True,
        "components": {
            "claim_integrity": 25,
            "canopy_loss_mismatch": 100,
            "neighborhood_anomaly": 50,
            "isolation_forest": 85,
        },
    },
    {
        "scenario_id": "synthetic-invalid-date",
        "archetype": "invalid date",
        "review_priority": True,
        "components": {
            "claim_integrity": 100,
            "canopy_loss_mismatch": None,
            "neighborhood_anomaly": 40,
            "isolation_forest": 60,
        },
    },
    {
        "scenario_id": "synthetic-legitimate-weather-loss",
        "archetype": "legitimate weather loss",
        "review_priority": False,
        "components": {
            "claim_integrity": 5,
            "canopy_loss_mismatch": 5,
            "neighborhood_anomaly": 10,
            "isolation_forest": 5,
        },
    },
)


def _score(scenario: dict[str, Any], excluded: str | None = None) -> float:
    available = [
        (name, weight)
        for name, weight in WEIGHTS.items()
        if name != excluded and scenario["components"].get(name) is not None
    ]
    total_weight = sum(weight for _, weight in available)
    if not total_weight:
        return 0.0
    return sum(float(scenario["components"][name]) * weight for name, weight in available) / total_weight


def _rank(scenarios: list[dict[str, Any]], excluded: str | None = None) -> list[dict[str, Any]]:
    ranked = [{**item, "score": round(_score(item, excluded), 2)} for item in scenarios]
    return sorted(ranked, key=lambda item: (-item["score"], item["scenario_id"]))


def _metrics(ranked: list[dict[str, Any]], k: int) -> dict[str, float | int]:
    priority_count = sum(bool(item["review_priority"]) for item in ranked)
    top_k = ranked[: min(k, len(ranked))]
    top_decile_count = max(1, ceil(len(ranked) / 10)) if ranked else 0
    top_decile = ranked[:top_decile_count]
    precision = sum(bool(item["review_priority"]) for item in top_k) / len(top_k) if top_k else 0.0
    recall = sum(bool(item["review_priority"]) for item in top_k) / priority_count if priority_count else 0.0
    prevalence = priority_count / len(ranked) if ranked else 0.0
    decile_precision = (
        sum(bool(item["review_priority"]) for item in top_decile) / len(top_decile) if top_decile else 0.0
    )
    return {
        "k": len(top_k),
        "precision_at_k": round(precision, 4),
        "recall_at_k": round(recall, 4),
        "top_decile_lift": round(decile_precision / prevalence, 4) if prevalence else 0.0,
    }


def benchmark_scenarios(k: int = 3) -> dict[str, Any]:
    """Calculate deterministic synthetic review-priority ranking metrics."""
    if k < 1:
        raise ValueError("k must be positive")
    ranked = _rank(list(SCENARIO_ARCHETYPES))
    ablation = {
        component: _metrics(_rank(list(SCENARIO_ARCHETYPES), excluded=component), k) for component in COMPONENTS
    }
    missing_scenarios = sum(any(score is None for score in item["components"].values()) for item in SCENARIO_ARCHETYPES)
    total = len(ranked)
    return {
        "result_type": "synthetic scenario results",
        "disclaimer": "Ranking, not proof of fraud. These synthetic scenario results are not real-world fraud accuracy.",
        "target_definition": "Synthetic review-priority archetypes indicate discrepancies for analyst verification; they are not fraud labels.",
        "scoring_version": str(_CONFIG["version"]),
        "scenario_count": total,
        "review_priority_count": sum(bool(item["review_priority"]) for item in ranked),
        "missing_data_rate": round(missing_scenarios / total, 4) if total else 0.0,
        "metrics": _metrics(ranked, k),
        "component_ablation": ablation,
        "scenarios": [
            {
                "scenario_id": item["scenario_id"],
                "archetype": item["archetype"],
                "review_priority": item["review_priority"],
                "score": item["score"],
                "missing_components": [name for name, score in item["components"].items() if score is None],
            }
            for item in ranked
        ],
    }
