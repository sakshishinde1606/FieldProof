"""Deterministic synthetic archetypes for benchmark harness development."""

SCENARIO_ARCHETYPES = (
    {"scenario_id": "synthetic-duplicate-claim", "archetype": "duplicate claim"},
    {"scenario_id": "synthetic-overclaimed-acreage", "archetype": "overclaimed acreage"},
    {"scenario_id": "synthetic-loss-outside-window", "archetype": "loss outside window"},
    {"scenario_id": "synthetic-healthy-canopy-total-loss", "archetype": "healthy canopy after claimed total loss"},
    {"scenario_id": "synthetic-invalid-date", "archetype": "invalid date"},
    {"scenario_id": "synthetic-legitimate-weather-loss", "archetype": "legitimate weather loss"},
)


def benchmark_scenarios() -> list[dict[str, str]]:
    """Return synthetic scenario descriptors without inventing outcome labels."""
    return [{**scenario, "result_type": "synthetic scenario result"} for scenario in SCENARIO_ARCHETYPES]
