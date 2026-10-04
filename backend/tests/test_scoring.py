from datetime import date

from app.services.scoring import load_scoring_config, score_claim


def example_inputs():
    claim = {
        "id": "claim-1",
        "loss_date": date(2025, 1, 15),
        "claim_date": date(2025, 1, 20),
        "claimed_area_ha": 3.5,
        "claimed_loss_pct": 80.0,
    }
    parcel = {"id": "parcel-1", "area_ha": 4.0}
    observations = [
        {
            "id": "before",
            "window_start": date(2024, 12, 1),
            "window_end": date(2024, 12, 31),
            "mean_ndvi": 0.72,
            "valid_pixel_pct": 90.0,
        },
        {
            "id": "after",
            "window_start": date(2025, 2, 1),
            "window_end": date(2025, 2, 28),
            "mean_ndvi": 0.70,
            "valid_pixel_pct": 92.0,
        },
    ]
    return claim, parcel, observations


def test_scoring_flags_are_yaml_driven_explainable_and_deterministic():
    claim, parcel, observations = example_inputs()
    config = load_scoring_config()
    claim["claimed_area_ha"] = 5.0
    result = score_claim(claim, parcel, observations, config=config)
    replay = score_claim(claim, parcel, observations, config=config)

    assert result == replay
    codes = {flag["code"] for flag in result.flags}
    assert codes == {"claimed_area_exceeds_parcel", "canopy_loss_not_observed"}
    assert all(
        flag["feature_values"] and flag["threshold"] is not None and flag["explanation"] for flag in result.flags
    )
    assert result.component_scores["canopy_loss_mismatch"] > 0
    assert result.scoring_version == config["version"]
    assert len(result.config_hash) == len(result.input_hash) == 64


def test_missing_low_coverage_observations_reduce_confidence_without_increasing_risk():
    claim, parcel, observations = example_inputs()
    full = score_claim(claim, parcel, observations)
    sparse = score_claim(claim, parcel, [{**observations[0], "valid_pixel_pct": 10.0}])

    assert sparse.missing_inputs
    assert sparse.confidence < full.confidence
    assert sparse.score <= full.score
    assert "canopy_loss_mismatch" not in sparse.component_scores


def test_missing_observations_force_insufficient_data_band_without_a_canopy_score():
    claim, parcel, _ = example_inputs()
    neighborhood = [{"id": str(index), "claimed_loss_pct": 40.0, "area_ratio": 1.0} for index in range(8)]
    isolation_cohort = [
        {"id": str(index), "area_ratio": 0.8 + (index % 5) * 0.03, "claimed_loss_pct": 35 + (index % 7)}
        for index in range(30)
    ]

    result = score_claim(claim, parcel, [], neighborhood=neighborhood, isolation_cohort=isolation_cohort)

    assert result.score > 50
    assert result.confidence == 0
    assert result.risk_band == "insufficient_data"
    assert "canopy_loss_mismatch" not in result.component_scores
    assert result.feature_values["insufficient_data_confidence_threshold"] == 50
    assert "insufficient_quality_observations" in result.missing_inputs


def test_missing_target_and_cohort_features_make_anomaly_components_unavailable():
    claim, _, observations = example_inputs()
    neighborhood = [{"id": str(index), "claimed_loss_pct": 40.0, "area_ratio": 1.0} for index in range(8)]
    isolation_cohort = [
        {"id": str(index), "area_ratio": 0.8 + (index % 5) * 0.03, "claimed_loss_pct": 35 + (index % 7)}
        for index in range(30)
    ]

    result = score_claim(
        claim,
        {"area_ha": 0},
        observations,
        neighborhood=neighborhood,
        isolation_cohort=isolation_cohort,
    )

    assert "neighborhood_anomaly" not in result.component_scores
    assert "isolation_forest" not in result.component_scores
    assert "neighborhood_target_features_unavailable" in result.missing_inputs
    assert "isolation_forest_target_features_unavailable" in result.missing_inputs


def test_incomplete_anomaly_cohorts_are_unavailable_and_do_not_add_weight():
    claim, parcel, observations = example_inputs()
    neighborhood = [{"id": str(index), "claimed_loss_pct": 40.0, "area_ratio": 1.0} for index in range(7)] + [
        {"id": "missing-area", "claimed_loss_pct": 40.0, "area_ratio": None}
    ]
    isolation_cohort = [{"id": str(index), "area_ratio": 0.9, "claimed_loss_pct": 40.0} for index in range(29)] + [
        {"id": "missing-loss", "area_ratio": 0.9, "claimed_loss_pct": None}
    ]

    result = score_claim(claim, parcel, observations, neighborhood=neighborhood, isolation_cohort=isolation_cohort)

    assert result.feature_values["neighborhood_anomaly"]["neighbor_count"] == 7
    assert result.feature_values["isolation_forest"]["cohort_count"] == 29
    assert "neighborhood_anomaly" not in result.component_scores
    assert "isolation_forest" not in result.component_scores


def test_duplicate_claim_is_only_a_review_signal():
    claim, parcel, observations = example_inputs()
    duplicate = {"id": "claim-2", "loss_date": date(2025, 1, 18)}
    result = score_claim(claim, parcel, observations, duplicate_claims=[duplicate])

    flag = next(flag for flag in result.flags if flag["code"] == "nearby_same_parcel_claim")
    assert "may reflect a valid separate claim" in flag["explanation"]
    assert flag["threshold"] == 14


def test_observed_canopy_decline_does_not_increase_mismatch_score():
    claim, parcel, observations = example_inputs()
    no_decline = score_claim(claim, parcel, observations)
    observations[1]["mean_ndvi"] = 0.35
    observed_decline = score_claim(claim, parcel, observations)

    assert (
        observed_decline.component_scores["canopy_loss_mismatch"] < no_decline.component_scores["canopy_loss_mismatch"]
    )


def test_neighborhood_component_is_unavailable_below_minimum_and_uses_neighbors_above_it():
    claim, parcel, observations = example_inputs()
    sparse = score_claim(
        claim, parcel, observations, neighborhood=[{"id": "p1", "claimed_loss_pct": 50, "area_ratio": 1}]
    )
    assert "neighborhood_anomaly" not in sparse.component_scores
    assert "neighborhood_cohort_below_minimum" in sparse.missing_inputs
    cohort = [{"id": str(index), "claimed_loss_pct": 40, "area_ratio": 1} for index in range(8)]
    result = score_claim(claim, parcel, observations, neighborhood=cohort)
    assert result.feature_values["neighborhood_anomaly"]["status"] == "available"
    assert result.feature_values["neighborhood_anomaly"]["neighbor_count"] == 8
    assert "neighborhood_anomaly" in result.component_scores


def test_isolation_forest_is_fixed_seed_persistable_and_explained():
    claim, parcel, observations = example_inputs()
    cohort = [
        {"id": str(index), "area_ratio": 0.8 + (index % 5) * 0.03, "claimed_loss_pct": 35 + (index % 7)}
        for index in range(30)
    ]
    first = score_claim(claim, parcel, observations, isolation_cohort=cohort)
    replay = score_claim(claim, parcel, observations, isolation_cohort=cohort)
    assert first == replay
    assert first.cohort_percentile is not None
    assert first.component_scores["isolation_forest"] >= 0
    assert first.component_scores["isolation_forest"] == round(100 - first.cohort_percentile, 2)
    details = first.feature_values["isolation_forest"]
    assert details["status"] == "available"
    assert details["feature_deviations"]["area_ratio"]["normalized_deviation"] >= 0


def test_synthetic_scenario_benchmark_has_archetypes_without_fraud_labels():
    from app.services.scenario_benchmarks import benchmark_scenarios

    result = benchmark_scenarios()
    assert result == benchmark_scenarios()
    assert result["result_type"] == "synthetic scenario results"
    assert result["scenario_count"] == 100
    assert result["review_priority_count"] == 40
    assert result["missing_data_rate"] == 0.2
    assert result["archetype_counts"] == {
        "healthy_canopy_after_claimed_total_loss": 10,
        "observed_ndvi_drop": 10,
        "legitimate_weather_loss": 60,
        "cloudy_or_missing_data": 20,
    }
    assert set(result["component_ablation"]) == {
        "claim_integrity",
        "canopy_loss_mismatch",
        "neighborhood_anomaly",
        "isolation_forest",
    }
    assert {item["archetype"] for item in result["scenarios"]} == {
        "healthy_canopy_after_claimed_total_loss",
        "observed_ndvi_drop",
        "legitimate_weather_loss",
        "cloudy_or_missing_data",
    }
    assert all("fraud" not in item for item in result["scenarios"])
    assert "not real-world fraud accuracy" in result["disclaimer"]
    assert "do not estimate operational performance" in result["interpretation_note"]


def test_synthetic_benchmark_requires_positive_k():
    import pytest

    from app.services.scenario_benchmarks import benchmark_scenarios

    with pytest.raises(ValueError, match="k must be positive"):
        benchmark_scenarios(k=0)


def test_benchmark_scores_production_fixtures_and_excludes_missing_evidence():
    from app.services.scenario_benchmarks import benchmark_scenarios, scenario_inputs

    report = benchmark_scenarios()
    actual = {item["scenario_id"]: item for item in report["scenarios"]}
    for scenario in scenario_inputs():
        expected = score_claim(**scenario["inputs"])
        item = actual[scenario["scenario_id"]]
        assert item["score"] == expected.score
        assert item["components"] == expected.component_scores
        assert item["input_hash"] == expected.input_hash
    cloudy = next(item for item in actual.values() if item["archetype"] == "cloudy_or_missing_data")
    control = next(item for item in actual.values() if item["archetype"] == "legitimate_weather_loss")
    assert cloudy["missing_components"] == ["canopy_loss_mismatch"]
    assert cloudy["confidence"] < control["confidence"]


def test_benchmark_metrics_use_review_targets_at_ranked_positions():
    from app.services.scenario_benchmarks import _metrics

    ranked = [{"review_priority": value} for value in [False, True, False, True]]
    assert _metrics(ranked, 2) == {"k": 2, "precision_at_k": 0.5, "recall_at_k": 0.5, "top_decile_lift": 0.0}
