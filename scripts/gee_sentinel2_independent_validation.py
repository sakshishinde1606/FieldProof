"""Independently re-query Sentinel-2 windows and write an auditable JSON report.

This script is read-only with respect to FieldProof and the supplied pilot files.
It queries Earth Engine and writes only to the explicitly selected report path.
"""

from __future__ import annotations

import argparse
import csv
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import ee

COLLECTION_ID = "COPERNICUS/S2_SR_HARMONIZED"
CLOUD_PERCENT_LIMIT = 80
MASKED_SCL_CLASSES = (3, 8, 9, 10, 11)
SCALE_METERS = 10
PERIODS = (
    ("pre_loss", date(2024, 12, 18), date(2025, 1, 17)),
    ("post_loss", date(2025, 1, 19), date(2025, 2, 18)),
)


def load_parcel(path: Path) -> tuple[dict[str, Any], str]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    features = (
        payload.get("features") if payload.get("type") == "FeatureCollection" else None
    )
    if not isinstance(features, list) or len(features) != 1:
        raise ValueError("GeoJSON must be a one-feature FeatureCollection")
    feature = features[0]
    geometry = feature.get("geometry") or {}
    if geometry.get("type") not in {"Polygon", "MultiPolygon"}:
        raise ValueError("Parcel geometry must be Polygon or MultiPolygon in EPSG:4326")
    parcel_ref = str(
        (feature.get("properties") or {}).get("parcel_ref", "REAL-LUDHIANA-001")
    )
    return geometry, parcel_ref


def load_stored_summary(path: Path | None) -> dict[str, dict[str, float]]:
    if path is None:
        return {}
    stored: dict[str, dict[str, float]] = {}
    with path.open(newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            period = row.get("period", "")
            if period in {name for name, _, _ in PERIODS}:
                stored[period] = {
                    "mean_ndvi": float(row["mean_ndvi_of_median_composite"]),
                    "median_ndvi": float(row["median_ndvi_of_median_composite"]),
                }
    return stored


def cloud_masked_ndvi(image: ee.Image) -> ee.Image:
    scl = image.select("SCL")
    clear = scl.neq(MASKED_SCL_CLASSES[0])
    for class_value in MASKED_SCL_CLASSES[1:]:
        clear = clear.And(scl.neq(class_value))
    return (
        image.normalizedDifference(["B8", "B4"])
        .rename("NDVI")
        .updateMask(clear)
        .copyProperties(
            image,
            [
                "system:time_start",
                "system:index",
                "PRODUCT_ID",
                "CLOUDY_PIXEL_PERCENTAGE",
            ],
        )
    )


def query_period(parcel: ee.Geometry, start: date, end: date) -> dict[str, Any]:
    scenes = (
        ee.ImageCollection(COLLECTION_ID)
        .filterBounds(parcel)
        .filterDate(start.isoformat(), (end + timedelta(days=1)).isoformat())
    )
    scenes_before_filter = int(scenes.size().getInfo())
    filtered = scenes.filter(
        ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", CLOUD_PERCENT_LIMIT)
    )
    image_count = int(filtered.size().getInfo())
    scene_list = filtered.sort("system:time_start").toList(image_count)
    scene_metadata = []
    for index in range(image_count):
        properties = (
            ee.Image(scene_list.get(index))
            .toDictionary(
                [
                    "system:index",
                    "system:time_start",
                    "PRODUCT_ID",
                    "CLOUDY_PIXEL_PERCENTAGE",
                ]
            )
            .getInfo()
            or {}
        )
        timestamp = properties.get("system:time_start")
        acquired = (
            datetime.fromtimestamp(timestamp / 1000, tz=UTC).isoformat()
            if timestamp is not None
            else None
        )
        scene_metadata.append(
            {
                "acquisition_datetime_utc": acquired,
                "acquisition_date_utc": acquired[:10] if acquired else None,
                "system_index": properties.get("system:index"),
                "product_id": properties.get("PRODUCT_ID"),
                "cloudy_pixel_percentage": properties.get("CLOUDY_PIXEL_PERCENTAGE"),
            }
        )

    result: dict[str, Any] = {
        "scenes_before_cloud_filter": scenes_before_filter,
        "images_after_scene_cloud_filter": image_count,
        "images": scene_metadata,
        "valid_pixel_coverage_pct": None,
        "mean_ndvi_of_median_composite": None,
        "median_ndvi_of_median_composite": None,
    }
    if image_count == 0:
        return result

    masked = filtered.map(cloud_masked_ndvi)
    composite = masked.median()
    reducer = ee.Reducer.mean().combine(reducer2=ee.Reducer.median(), sharedInputs=True)
    stats = (
        composite.reduceRegion(
            reducer=reducer,
            geometry=parcel,
            scale=SCALE_METERS,
            maxPixels=10_000_000,
            bestEffort=False,
        ).getInfo()
        or {}
    )
    valid_pixels = (
        masked.select("NDVI").count().gt(0).unmask(0, False).rename("valid_pixel")
    )
    coverage = (
        valid_pixels.reduceRegion(
            reducer=ee.Reducer.mean(),
            geometry=parcel,
            scale=SCALE_METERS,
            maxPixels=10_000_000,
            bestEffort=False,
        ).getInfo()
        or {}
    ).get("valid_pixel")
    result.update(
        {
            "valid_pixel_coverage_pct": None
            if coverage is None
            else float(coverage) * 100,
            "mean_ndvi_of_median_composite": stats.get("NDVI_mean"),
            "median_ndvi_of_median_composite": stats.get("NDVI_median"),
        }
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--geojson",
        type=Path,
        default=Path("C:/fieldproof-private/REAL-LUDHIANA-001.geojson"),
    )
    parser.add_argument("--project", default="fieldproof-pilot")
    parser.add_argument(
        "--compare-csv",
        type=Path,
        default=Path("C:/fieldproof-private/REAL-LUDHIANA-001-s2-validation.csv"),
        help="Optional existing source summary; read only and never overwritten",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(
            "C:/fieldproof-private/REAL-LUDHIANA-001-s2-independent-validation.json"
        ),
    )
    args = parser.parse_args()
    geometry, parcel_ref = load_parcel(args.geojson)
    stored = load_stored_summary(
        args.compare_csv if args.compare_csv.exists() else None
    )

    ee.Initialize(project=args.project)
    parcel = ee.Geometry(geometry)
    periods = []
    for name, start, end in PERIODS:
        result = query_period(parcel, start, end)
        existing = stored.get(name)
        comparison = None
        if existing is not None:
            mean = result["mean_ndvi_of_median_composite"]
            median = result["median_ndvi_of_median_composite"]
            comparison = {
                "stored_csv_mean_ndvi": existing["mean_ndvi"],
                "independent_mean_ndvi": mean,
                "mean_absolute_difference": None
                if mean is None
                else abs(mean - existing["mean_ndvi"]),
                "stored_csv_median_ndvi": existing["median_ndvi"],
                "independent_median_ndvi": median,
                "median_absolute_difference": None
                if median is None
                else abs(median - existing["median_ndvi"]),
            }
        periods.append(
            {
                "name": name,
                "start_inclusive": start.isoformat(),
                "end_inclusive": end.isoformat(),
                **result,
                "stored_csv_comparison": comparison,
            }
        )

    pre_mean = periods[0]["mean_ndvi_of_median_composite"]
    post_mean = periods[1]["mean_ndvi_of_median_composite"]
    report = {
        "parcel_ref": parcel_ref,
        "project_id": args.project,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "collection": COLLECTION_ID,
        "processing_parameters": {
            "date_filter": "start inclusive, end exclusive in Earth Engine; requested end dates included by querying next day",
            "scene_cloud_filter": f"CLOUDY_PIXEL_PERCENTAGE < {CLOUD_PERCENT_LIMIT}",
            "pixel_cloud_mask": f"SCL classes {', '.join(map(str, MASKED_SCL_CLASSES))} masked",
            "ndvi_formula": "(B8 - B4) / (B8 + B4), Earth Engine normalizedDifference",
            "temporal_aggregation": "per-pixel median of masked scene NDVI",
            "spatial_aggregation": "mean and median of the per-pixel median NDVI composite over parcel geometry",
            "valid_pixel_coverage": "parcel-area mean of count(valid masked NDVI observations) > 0; masked to zero outside valid pixels",
            "scale_m": SCALE_METERS,
            "max_pixels": 10_000_000,
            "best_effort": False,
        },
        "periods": periods,
        "post_minus_pre_mean_ndvi": None
        if pre_mean is None or post_mean is None
        else post_mean - pre_mean,
        "claim_context": {
            "loss_date": "2025-01-18",
            "claimed_loss_pct": 90,
            "status": "synthetic, not verified ground truth",
        },
        "source_comparison_note": "Comparison checks stored CSV summary values; the CSV has counts but no acquisition IDs, so scene provenance is established only by this independent query output.",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2, allow_nan=False))
    print(f"Report written: {args.output}")


if __name__ == "__main__":
    main()
