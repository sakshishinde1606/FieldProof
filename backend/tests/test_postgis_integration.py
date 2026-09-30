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
