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


class FakeInfo:
    def __init__(self, value):
        self.value = value

    def getInfo(self):
        return self.value


class FakeMaskExpression:
    def __init__(self, values: list[int]) -> None:
        self.values = values

    def And(self, other):
        return other


class FakeScl:
    def __init__(self) -> None:
        self.neq_values: list[int] = []

    def neq(self, value: int) -> FakeMaskExpression:
        self.neq_values.append(value)
        return FakeMaskExpression(self.neq_values)


class FakeImage:
    def __init__(self, name: str, scl: FakeScl | None = None) -> None:
        self.name = name
        self.scl = scl or FakeScl()
        self.mask_expression = None
        self.copied_properties = None

    def select(self, band: str):
        assert band == "SCL"
        return self.scl

    def normalizedDifference(self, bands):
        assert bands == ["B8", "B4"]
        return FakeImage("ndvi", self.scl)

    def rename(self, band: str):
        self.name = band
        return self

    def updateMask(self, expression):
        self.mask_expression = expression
        return self

    def copyProperties(self, image, properties):
        self.copied_properties = properties
        return self

    def mask(self):
        return FakeImage("mask")

    def reduceRegion(self, *, reducer, geometry, scale, maxPixels):
        assert scale == 10
        assert maxPixels == 1_000_000_000
        if self.name == "NDVI":
            return FakeInfo({"NDVI": 0.62})
        assert self.name == "valid_pixel_fraction"
        return FakeInfo({"valid_pixel_fraction": 0.875})


class FakeCollection:
    def __init__(self, image_count: int) -> None:
        self.image_count = image_count
        self.bound = None
        self.date_range = None
        self.cloud_filter = None
        self.masked_image = None

    def filterBounds(self, geometry):
        self.bound = geometry
        return self

    def filterDate(self, start: str, end: str):
        self.date_range = (start, end)
        return self

    def filter(self, condition):
        self.cloud_filter = condition
        return self

    def size(self):
        return FakeInfo(self.image_count)

    def map(self, callback):
        self.masked_image = callback(FakeImage("source"))
        return self

    def median(self):
        return FakeImage("NDVI")


class FakeFilter:
    @staticmethod
    def lt(name: str, value: int):
        return (name, value)


class FakeReducer:
    @staticmethod
    def mean():
        return "mean"


class FakeEE:
    Filter = FakeFilter
    Reducer = FakeReducer

    def __init__(self, image_count: int) -> None:
        self.image_count = image_count
        self.initialized_with = None
        self.collection = None

    def Initialize(self, **kwargs):
        self.initialized_with = kwargs

    def Geometry(self, geometry):
        return geometry

    def ImageCollection(self, collection_id: str):
        assert collection_id == "COPERNICUS/S2_SR_HARMONIZED"
        self.collection = FakeCollection(self.image_count)
        return self.collection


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


def parcel_geometry() -> dict:
    return {
        "type": "Polygon",
        "coordinates": [[[75.7, 30.7], [75.701, 30.7], [75.701, 30.701], [75.7, 30.7]]],
    }


def test_live_gee_path_filters_masks_composites_and_returns_coverage(tmp_path: Path) -> None:
    cache = MemoryCache()
    gee = FakeEE(image_count=2)
    adapter = FixtureReplayAdapter(fixture_file(tmp_path), cache, gee_api=gee, gee_project="test-project")

    result = adapter.fetch(
        "P-1",
        start=date(2025, 1, 1),
        end=date(2025, 1, 31),
        mode="live",
        parcel_geometry=parcel_geometry(),
    )

    assert gee.initialized_with == {"project": "test-project"}
    assert gee.collection.date_range == ("2025-01-01", "2025-02-01")
    assert gee.collection.cloud_filter == ("CLOUDY_PIXEL_PERCENTAGE", 80)
    assert gee.collection.masked_image.scl.neq_values == [3, 8, 9, 10, 11]
    assert result.source == "sentinel2_gee"
    assert result.cache_hit is False
    assert result.coverage_metadata["image_count"] == 2
    assert result.coverage_metadata["valid_pixel_pct"] == 87.5
    assert result.coverage_metadata["empty_window"] is False
    assert result.observations[0].mean_ndvi == 0.62
    assert result.observations[0].valid_pixel_pct == 87.5
    assert result.observations[0].cloud_free_obs_count == 2
    assert result.raw_object_key.startswith("gee/raw/sentinel2_gee/P-1/")


def test_live_gee_empty_window_returns_explicit_missing_observation(tmp_path: Path) -> None:
    gee = FakeEE(image_count=0)
    adapter = FixtureReplayAdapter(fixture_file(tmp_path), MemoryCache(), gee_api=gee)

    result = adapter.fetch(
        "P-1",
        start=date(2025, 2, 1),
        end=date(2025, 2, 28),
        mode="live",
        parcel_geometry=parcel_geometry(),
    )

    observation = result.observations[0]
    assert result.coverage_metadata == {
        "collection": "COPERNICUS/S2_SR_HARMONIZED",
        "cloud_percentage_threshold": 80,
        "date_start": "2025-02-01",
        "date_end": "2025-02-28",
        "image_count": 0,
        "scale_m": 10,
        "empty_window": True,
        "valid_pixel_pct": 0.0,
    }
    assert observation.mean_ndvi is None
    assert observation.valid_pixel_pct == 0.0
    assert observation.cloud_free_obs_count == 0
    assert observation.feature_metadata["empty_window"] is True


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
