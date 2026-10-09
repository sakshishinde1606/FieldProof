"""Validate and import recorded Sentinel-2 pilot observations."""

from __future__ import annotations

import csv
import hashlib
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Observation, Parcel
from app.services.observation_ingestion import RawResponseCache

PILOT_SOURCE = "sentinel2_pilot"
EXPECTED_PERIODS = {"pre_loss", "post_loss"}
REQUIRED_COLUMNS = {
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
}


def _parse_date(value: str, field: str) -> date:
    for fmt in ("%Y-%m-%d", "%d-%m-%Y"):
        try:
            return date.fromisoformat(value) if fmt == "%Y-%m-%d" else datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"{field} must be YYYY-MM-DD or DD-MM-YYYY")


def _float(value: str, field: str, lower: float, upper: float) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if not lower <= number <= upper:
        raise ValueError(f"{field} must be between {lower} and {upper}")
    return number


def load_pilot_csv(path: Path, parcel_ref: str) -> list[dict[str, Any]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        columns = set(reader.fieldnames or [])
        missing = REQUIRED_COLUMNS - columns
        if missing:
            raise ValueError(f"Pilot CSV is missing columns: {', '.join(sorted(missing))}")
        rows = list(reader)
    if len(rows) != 2:
        raise ValueError("Pilot CSV must contain exactly two observation rows")
    seen: set[str] = set()
    normalized: list[dict[str, Any]] = []
    for row in rows:
        if row.get("parcel_ref") != parcel_ref:
            raise ValueError("Every pilot row must use the requested parcel reference")
        period = row.get("period", "")
        if period not in EXPECTED_PERIODS or period in seen:
            raise ValueError("Pilot CSV must contain one pre_loss and one post_loss row")
        seen.add(period)
        start = _parse_date(row["start_inclusive"], "start_inclusive")
        end = _parse_date(row["end_inclusive"], "end_inclusive")
        if start > end:
            raise ValueError("Observation window start must be before its end")
        image_count_before = int(row["scenes_before_cloud_filter"])
        image_count_after = int(row["images_after_scene_cloud_filter"])
        scale_m = int(row["scale_m"])
        if image_count_before < 0 or image_count_after < 0:
            raise ValueError("image counts must be non-negative")
        if scale_m <= 0:
            raise ValueError("scale_m must be positive")
        normalized.append(
            {
                "row": row,
                "period": period,
                "window_start": start,
                "window_end": end,
                "loss_date": _parse_date(row["loss_date"], "loss_date"),
                "image_count": image_count_after,
                "valid_pixel_pct": _float(row["valid_pixel_coverage_pct"], "valid_pixel_coverage_pct", 0, 100),
                "mean_ndvi": _float(row["mean_ndvi_of_median_composite"], "mean_ndvi_of_median_composite", -1, 1),
                "median_ndvi": _float(row["median_ndvi_of_median_composite"], "median_ndvi_of_median_composite", -1, 1),
                "claimed_loss_pct": _float(row["claimed_loss_pct"], "claimed_loss_pct", 0, 100),
            }
        )
    if seen != EXPECTED_PERIODS:
        raise ValueError("Pilot CSV must contain one pre_loss and one post_loss row")
    return sorted(normalized, key=lambda item: item["window_start"])


def import_pilot_observations(
    db: Session, parcel: Parcel, csv_path: Path, cache: RawResponseCache | None = None
) -> int:
    rows = load_pilot_csv(csv_path, parcel.parcel_ref)
    existing = db.scalars(
        select(Observation).where(Observation.parcel_id == parcel.id, Observation.source == PILOT_SOURCE)
    ).all()
    existing_keys = {(item.window_start, item.window_end) for item in existing}
    incoming_keys = {(item["window_start"], item["window_end"]) for item in rows}
    if existing_keys & incoming_keys:
        raise ValueError("Pilot observations already exist for one or more windows; refusing to overwrite")
    raw_key = f"gee/raw/{PILOT_SOURCE}/{parcel.parcel_ref}/{csv_path.stem}.json"
    payload = {
        "schema_version": 1,
        "source": PILOT_SOURCE,
        "parcel_ref": parcel.parcel_ref,
        "csv_file": csv_path.name,
        "rows": [item["row"] for item in rows],
    }
    if cache is not None:
        cache.put_json(raw_key, payload)
    for item in rows:
        row = item["row"]
        metadata = {
            "provenance_type": "recorded_earth_engine_pilot",
            "collection": row["collection"],
            "scene_cloud_filter": row["scene_cloud_filter"],
            "pixel_cloud_mask": row["pixel_cloud_mask"],
            "scale_m": int(row["scale_m"]),
            "period": item["period"],
            "image_count_before_cloud_filter": int(row.get("scenes_before_cloud_filter") or 0),
            "image_count_after_cloud_filter": item["image_count"],
            "median_ndvi": item["median_ndvi"],
            "post_minus_pre_mean_ndvi": float(row.get("post_minus_pre_mean_ndvi") or 0),
            "claim_type": row["claim_type"],
            "synthetic_claim": True,
            "loss_not_ground_truth_verified": True,
            "source_csv": csv_path.name,
        }
        composite_id = hashlib.sha256(
            f"{PILOT_SOURCE}:{parcel.parcel_ref}:{item['window_start']}:{item['window_end']}".encode()
        ).hexdigest()[:24]
        db.add(
            Observation(
                parcel_id=parcel.id,
                window_start=item["window_start"],
                window_end=item["window_end"],
                source=PILOT_SOURCE,
                composite_id=composite_id,
                mean_ndvi=item["mean_ndvi"],
                valid_pixel_pct=item["valid_pixel_pct"],
                cloud_free_obs_count=item["image_count"],
                raw_object_key=raw_key,
                feature_metadata=metadata,
            )
        )
    return len(rows)


def pilot_payload_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
