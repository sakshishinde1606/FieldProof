import csv
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.services.pilot_ingestion import PILOT_SOURCE, import_pilot_observations, load_pilot_csv


def write_csv(path: Path) -> None:
    columns = [
        "parcel_ref",
        "claim_type",
        "claimed_loss_pct",
        "loss_date",
        "period",
        "start_inclusive",
        "end_inclusive",
        "collection",
        "scenes_before_cloud_filter",
        "images_after_scene_cloud_filter",
        "scene_cloud_filter",
        "pixel_cloud_mask",
        "scale_m",
        "valid_pixel_coverage_pct",
        "mean_ndvi_of_median_composite",
        "median_ndvi_of_median_composite",
        "post_minus_pre_mean_ndvi",
    ]
    rows = [
        [
            "PILOT-001",
            "synthetic claim; loss not ground-truth verified",
            "90",
            "18-01-2025",
            "pre_loss",
            "18-12-2024",
            "17-01-2025",
            "COPERNICUS/S2_SR_HARMONIZED",
            "6",
            "3",
            "CLOUDY_PIXEL_PERCENTAGE < 80",
            "SCL classes 3, 8, 9, 10, 11 masked",
            "10",
            "100",
            "0.14",
            "0.13",
            "0.02",
        ],
        [
            "PILOT-001",
            "synthetic claim; loss not ground-truth verified",
            "90",
            "18-01-2025",
            "post_loss",
            "19-01-2025",
            "18-02-2025",
            "COPERNICUS/S2_SR_HARMONIZED",
            "6",
            "5",
            "CLOUDY_PIXEL_PERCENTAGE < 80",
            "SCL classes 3, 8, 9, 10, 11 masked",
            "10",
            "100",
            "0.16",
            "0.15",
            "0.02",
        ],
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(columns)
        writer.writerows(rows)


class FakeCache:
    def __init__(self) -> None:
        self.values = {}

    def put_json(self, key, payload) -> None:
        self.values[key] = payload


class ScalarResult:
    def __init__(self, values):
        self.values = values

    def all(self):
        return self.values


class FakeDB:
    def __init__(self, existing=None):
        self.existing = existing or []
        self.added = []

    def scalars(self, _statement):
        return ScalarResult(self.existing)

    def add(self, value):
        self.added.append(value)


def test_load_pilot_csv_validates_two_windows(tmp_path: Path):
    path = tmp_path / "pilot.csv"
    write_csv(path)
    rows = load_pilot_csv(path, "PILOT-001")
    assert [row["period"] for row in rows] == ["pre_loss", "post_loss"]
    assert rows[0]["window_start"] == date(2024, 12, 18)
    assert rows[1]["mean_ndvi"] == 0.16


def test_import_preserves_provenance_and_rejects_duplicates(tmp_path: Path):
    path = tmp_path / "pilot.csv"
    write_csv(path)
    parcel = SimpleNamespace(id=uuid4(), parcel_ref="PILOT-001")
    cache = FakeCache()
    db = FakeDB()
    assert import_pilot_observations(db, parcel, path, cache) == 2
    assert len(db.added) == 2
    assert all(item.source == PILOT_SOURCE for item in db.added)
    assert db.added[0].feature_metadata["collection"] == "COPERNICUS/S2_SR_HARMONIZED"
    assert db.added[0].feature_metadata["loss_not_ground_truth_verified"] is True
    assert len(cache.values) == 1
    db.existing = db.added
    with pytest.raises(ValueError, match="already exist"):
        import_pilot_observations(db, parcel, path, cache)
