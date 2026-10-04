"""Optional read-only PostGIS smoke coverage for configured integration runs."""

import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError


def test_postgis_transform_and_neighborhood_distance():
    database_url = os.environ.get("FIELDPROOF_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("set FIELDPROOF_TEST_DATABASE_URL to run PostGIS integration coverage")
    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            try:
                extension, distance_m = connection.execute(
                    text(
                        "SELECT postgis_full_version(), ST_Distance("
                        "ST_Transform(ST_SetSRID(ST_Point(75.7, 30.7), 4326), 32643), "
                        "ST_Transform(ST_SetSRID(ST_Point(75.71, 30.7), 4326), 32643))"
                    )
                ).one()
            except SQLAlchemyError as exc:
                pytest.skip(f"configured database is unavailable or lacks PostGIS: {exc}")
        assert "POSTGIS" in extension.upper()
        assert 900 <= distance_m <= 1200
    finally:
        engine.dispose()


def test_assessment_band_constraint_accepts_insufficient_data():
    database_url = os.environ.get("FIELDPROOF_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("set FIELDPROOF_TEST_DATABASE_URL to run PostGIS integration coverage")
    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        with engine.begin() as connection:
            try:
                constraint = connection.execute(
                    text(
                        "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                        "WHERE conrelid = 'assessments'::regclass AND conname = 'ck_assessment_band'"
                    )
                ).scalar_one()
            except SQLAlchemyError as exc:
                pytest.skip(f"configured database is unavailable or not migrated: {exc}")

            assert "insufficient_data" in constraint
            connection.execute(
                text("CREATE TEMP TABLE assessment_band_probe (LIKE assessments INCLUDING CONSTRAINTS) ON COMMIT DROP")
            )
            connection.execute(
                text(
                    "INSERT INTO assessment_band_probe "
                    "(id, claim_id, assessed_at, score, risk_band, confidence, component_scores, "
                    "rule_flags, feature_values, missing_inputs, scoring_version, config_hash, input_hash) "
                    "VALUES (gen_random_uuid(), gen_random_uuid(), now(), 0, 'insufficient_data', 0, "
                    "'{}'::jsonb, '[]'::jsonb, '{\"unavailable_component_weight\": 1}'::jsonb, "
                    "'[\"missing_observations\"]'::jsonb, '2024-25.2', 'config', 'input')"
                )
            )
    finally:
        engine.dispose()
