from datetime import date
from pathlib import Path
from uuid import uuid4

from app.cli import synthetic_fixture_refs
from app.services.demo_fixtures import synthetic_parcel_archetype, synthetic_parcel_archetype_from_ref
from app.services.observation_ingestion import BatchParcelInput, CacheMiss, FixtureReplayAdapter


def fixture_path() -> Path:
    return Path(__file__).resolve().parents[2] / "data" / "fixtures" / "gee" / "parcel-observations.json"


class MemoryCache:
    def __init__(self):
        self.objects = {}

    def get_json(self, key):
        if key not in self.objects:
            raise CacheMiss(key)
        return self.objects[key]

    def put_json(self, key, value):
        self.objects[key] = value


def test_fixture_covers_each_seeded_parcel_with_its_deterministic_archetype():
    path = fixture_path()
    refs = synthetic_fixture_refs(path)
    adapter = FixtureReplayAdapter(path, MemoryCache())

    assert len(refs) == 40
    assert "SYNTH-P-027" in refs
    assert {synthetic_parcel_archetype_from_ref(ref) for ref in refs} == {
        "healthy_canopy_after_claimed_total_loss",
        "observed_ndvi_drop",
        "legitimate_weather_loss",
        "cloudy_or_missing_data",
    }
    for ref in refs:
        result = adapter.fetch(ref, start=date(1900, 1, 1), end=date(2100, 12, 31))
        assert result.parcel_ref == ref
        assert len(result.observations) == 6


def test_fixture_batch_replays_healthy_drop_weather_and_cloudy_profiles():
    path = fixture_path()
    adapter = FixtureReplayAdapter(path, MemoryCache())
    refs = synthetic_fixture_refs(path)
    result = adapter.fetch_batch(
        [BatchParcelInput(uuid4(), ref) for ref in refs],
        start=date(1900, 1, 1),
        end=date(2100, 12, 31),
        mode="fixture",
    )
    by_ref = {item.parcel_ref: item for item in result.parcel_results}

    assert len(by_ref) == 40
    assert all(item.error is None for item in result.parcel_results)
    healthy = by_ref["SYNTH-P-001"].observations
    observed_drop = by_ref["SYNTH-P-002"].observations
    weather = by_ref["SYNTH-P-003"].observations
    cloudy = by_ref["SYNTH-P-009"].observations
    assert healthy[-1].mean_ndvi > 0.6
    assert observed_drop[1].mean_ndvi > observed_drop[4].mean_ndvi
    assert weather[1].mean_ndvi > weather[4].mean_ndvi
    assert all(item.valid_pixel_pct == 20 for item in cloudy)
    assert synthetic_parcel_archetype(27) == "legitimate_weather_loss"
