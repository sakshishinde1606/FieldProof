import json
from datetime import date
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy.dialects.postgresql import dialect

from app.services.observation_ingestion import (
    AdapterResult,
    CacheMiss,
    FixtureReplayAdapter,
    MinioRawResponseCache,
    ObservationPayload,
    upsert_observations,
)


class MemoryCache:
    def __init__(self) -> None:
        self.objects: dict[str, dict] = {}

    def get_json(self, object_key: str) -> dict:
        if object_key not in self.objects:
            raise CacheMiss(object_key)
        return self.objects[object_key]

    def put_json(self, object_key: str, payload: dict) -> None:
        self.objects[object_key] = payload


class FakeMinioResponse:
    def __init__(self, body: bytes) -> None:
        self.body = body

    def read(self) -> bytes:
        return self.body

    def close(self) -> None:
        pass

    def release_conn(self) -> None:
        pass


class FakeMinioClient:
    def __init__(self) -> None:
        self.buckets: set[str] = set()
        self.objects: dict[tuple[str, str], bytes] = {}

    def bucket_exists(self, bucket: str) -> bool:
        return bucket in self.buckets

    def make_bucket(self, bucket: str) -> None:
        self.buckets.add(bucket)

    def put_object(self, bucket: str, object_key: str, data, *, length: int, content_type: str) -> None:
        assert content_type == "application/json"
        body = data.read()
        assert len(body) == length
        self.objects[(bucket, object_key)] = body

    def get_object(self, bucket: str, object_key: str) -> FakeMinioResponse:
        return FakeMinioResponse(self.objects[(bucket, object_key)])


def test_minio_cache_round_trip_creates_bucket_and_preserves_json() -> None:
    cache = MinioRawResponseCache(FakeMinioClient(), "fieldproof-evidence")
    payload = {"parcel_ref": "P-1", "observations": [{"mean_ndvi": 0.6}]}

    cache.put_json("gee/raw/test.json", payload)

    assert cache.get_json("gee/raw/test.json") == payload


def fixture_file(tmp_path: Path) -> Path:
    path = tmp_path / "fixture.json"
    path.write_text(
        json.dumps(
            {
                "parcel_ref": "P-1",
                "source": "sentinel2_fixture",
                "observations": [
                    {
                        "window_start": "2025-01-01",
                        "window_end": "2025-01-31",
                        "mean_ndvi": 0.6,
                        "valid_pixel_pct": 90,
                        "cloud_free_obs_count": 2,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    return path


def test_fixture_then_replay_uses_same_cached_raw_response(tmp_path: Path) -> None:
    cache = MemoryCache()
    path = fixture_file(tmp_path)
    adapter = FixtureReplayAdapter(path, cache)

    first = adapter.fetch("P-1")
    assert first.cache_hit is False
    assert len(cache.objects) == 1

    path.write_text("not valid JSON", encoding="utf-8")
    replay = adapter.fetch("P-1", mode="replay")

    assert replay.cache_hit is True
    assert replay.raw_object_key == first.raw_object_key
    assert replay.observations == first.observations


def test_replay_requires_a_cached_response(tmp_path: Path) -> None:
    adapter = FixtureReplayAdapter(fixture_file(tmp_path), MemoryCache())
    with pytest.raises(CacheMiss):
        adapter.fetch("P-1", mode="replay")


class RecordingSession:
    def __init__(self) -> None:
        self.statements = []

    def execute(self, statement) -> None:
        self.statements.append(statement)


def test_upsert_deduplicates_windows_and_targets_observation_unique_key() -> None:
    observation = ObservationPayload(
        window_start=date(2025, 1, 1),
        window_end=date(2025, 1, 31),
        source="sentinel2_fixture",
        composite_id="fixture-1",
        mean_ndvi=0.6,
        valid_pixel_pct=90,
        cloud_free_obs_count=2,
        rainfall_mm=None,
        temperature_anomaly_c=None,
        feature_metadata={"fixture": True},
    )
    result = AdapterResult(
        parcel_ref="P-1",
        source="sentinel2_fixture",
        observations=(observation, observation),
        raw_object_key="gee/raw/sentinel2_fixture/P-1/all_all.json",
        cache_hit=True,
    )
    db = RecordingSession()

    assert upsert_observations(db, uuid4(), result) == 1
    sql = str(db.statements[0].compile(dialect=dialect()))
    assert "ON CONFLICT (parcel_id, window_start, window_end, source) DO UPDATE" in sql
