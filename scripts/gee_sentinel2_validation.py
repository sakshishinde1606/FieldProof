"""Compare Sentinel-2 NDVI and valid-pixel coverage before and after a claim date.

This is a standalone feasibility check. It reads one local GeoJSON parcel and
writes a CSV summary; it does not import data into FieldProof or change scoring.
"""

from __future__ import annotations

import argparse
import csv
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import ee

COLLECTION_ID = "COPERNICUS/S2_SR_HARMONIZED"
CLOUD_PERCENT_LIMIT = 80
SCALE_METERS = 10
LOSS_DATE = date(2025, 1, 18)
CLAIMED_LOSS_PERCENT = 90
PERIODS = (
    ("pre_loss", date(2024, 12, 18), date(2025, 1, 17)),
    ("post_loss", date(2025, 1, 19), date(2025, 2, 18)),
)
MASKED_SCL_CLASSES = (3, 8, 9, 10, 11)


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
        raise ValueError(
            "Parcel geometry must be a Polygon or MultiPolygon in EPSG:4326"
        )
    parcel_ref = str(
        (feature.get("properties") or {}).get("parcel_ref", "pilot-parcel")
    )
    return geometry, parcel_ref


def cloud_masked_ndvi(image: ee.Image) -> ee.Image:
    scl = image.select("SCL")
    clear = scl.neq(MASKED_SCL_CLASSES[0])
    for class_value in MASKED_SCL_CLASSES[1:]:
        clear = clear.And(scl.neq(class_value))
    return image.normalizedDifference(["B8", "B4"]).rename("NDVI").updateMask(clear)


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
    result: dict[str, Any] = {
        "scenes_before_cloud_filter": scenes_before_filter,
        "images_after_scene_cloud_filter": image_count,
        "valid_pixel_coverage_pct": 0.0 if image_count == 0 else None,
        "mean_ndvi": None,
        "median_ndvi": None,
    }
    if image_count == 0:
        return result

    masked = filtered.map(cloud_masked_ndvi)
    composite = masked.median()
    ndvi_reducer = ee.Reducer.mean().combine(
        reducer2=ee.Reducer.median(), sharedInputs=True
    )
    ndvi_stats = (
        composite.reduceRegion(
            reducer=ndvi_reducer,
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
    coverage_stats = (
        valid_pixels.reduceRegion(
            reducer=ee.Reducer.mean(),
            geometry=parcel,
            scale=SCALE_METERS,
            maxPixels=10_000_000,
            bestEffort=False,
        ).getInfo()
        or {}
    )
    coverage = coverage_stats.get("valid_pixel")
    result.update(
        {
            "valid_pixel_coverage_pct": None
            if coverage is None
            else round(float(coverage) * 100, 2),
            "mean_ndvi": ndvi_stats.get("NDVI_mean"),
            "median_ndvi": ndvi_stats.get("NDVI_median"),
        }
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--geojson",
        type=Path,
        default=Path("C:/fieldproof-private/REAL-LUDHIANA-001-pilot.geojson"),
    )
    parser.add_argument("--project", default="fieldproof-pilot")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("C:/fieldproof-private/REAL-LUDHIANA-001-s2-validation.csv"),
    )
    args = parser.parse_args()
    geometry, parcel_ref = load_parcel(args.geojson)

    ee.Initialize(project=args.project)
    parcel = ee.Geometry(geometry)
    results = [
        (name, start, end, query_period(parcel, start, end))
        for name, start, end in PERIODS
    ]
    pre = results[0][3]
    post = results[1][3]
    ndvi_difference = None
    if pre["mean_ndvi"] is not None and post["mean_ndvi"] is not None:
        ndvi_difference = float(post["mean_ndvi"]) - float(pre["mean_ndvi"])

    fields = [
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
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fields)
        writer.writeheader()
        for name, start, end, values in results:
            writer.writerow(
                {
                    "parcel_ref": parcel_ref,
                    "claim_type": "synthetic claim; loss not ground-truth verified",
                    "claimed_loss_pct": CLAIMED_LOSS_PERCENT,
                    "loss_date": LOSS_DATE.isoformat(),
                    "period": name,
                    "start_inclusive": start.isoformat(),
                    "end_inclusive": end.isoformat(),
                    "collection": COLLECTION_ID,
                    "scenes_before_cloud_filter": values["scenes_before_cloud_filter"],
                    "images_after_scene_cloud_filter": values[
                        "images_after_scene_cloud_filter"
                    ],
                    "scene_cloud_filter": f"CLOUDY_PIXEL_PERCENTAGE < {CLOUD_PERCENT_LIMIT}",
                    "pixel_cloud_mask": "SCL classes 3, 8, 9, 10, 11 masked",
                    "scale_m": SCALE_METERS,
                    "valid_pixel_coverage_pct": values["valid_pixel_coverage_pct"],
                    "mean_ndvi_of_median_composite": values["mean_ndvi"],
                    "median_ndvi_of_median_composite": values["median_ndvi"],
                    "post_minus_pre_mean_ndvi": ndvi_difference,
                }
            )

    print(f"CSV written: {args.output}")
    for name, start, end, values in results:
        print(
            f"{name} ({start} through {end}): "
            f"{values['images_after_scene_cloud_filter']} filtered images, "
            f"{values['valid_pixel_coverage_pct']}% valid pixels, "
            f"mean NDVI {values['mean_ndvi']}, median NDVI {values['median_ndvi']}"
        )
    print(f"Post-loss minus pre-loss mean NDVI: {ndvi_difference}")
    if any(row[3]["images_after_scene_cloud_filter"] == 0 for row in results):
        print(
            "Assessment sufficiency: insufficient; at least one period has no filtered images."
        )
    elif any(row[3]["valid_pixel_coverage_pct"] is None for row in results):
        print(
            "Assessment sufficiency: undetermined; valid-pixel coverage could not be calculated."
        )
    else:
        print(
            "Assessment sufficiency: imagery metrics are available. "
            "This spike alone does not establish sufficient temporal evidence or validate the synthetic claim."
        )


if __name__ == "__main__":
    main()
