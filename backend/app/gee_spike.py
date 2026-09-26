"""One-parcel Sentinel-2 feasibility spike; requires authoritative parcel GeoJSON and GEE auth."""

import argparse
import json
from datetime import date, timedelta
from pathlib import Path

import ee


def cloud_mask(image: ee.Image) -> ee.Image:
    scl = image.select("SCL")
    clear = scl.neq(3).And(scl.neq(8)).And(scl.neq(9)).And(scl.neq(10)).And(scl.neq(11))
    ndvi = image.normalizedDifference(["B8", "B4"]).rename("NDVI")
    return ndvi.updateMask(clear).copyProperties(image, ["system:time_start", "CLOUDY_PIXEL_PERCENTAGE"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--geojson", type=Path, required=True, help="Authoritative one-parcel GeoJSON FeatureCollection"
    )
    parser.add_argument("--project", required=True, help="Google Cloud project registered for Earth Engine")
    parser.add_argument("--start", type=date.fromisoformat, default=date(2024, 11, 1))
    parser.add_argument("--end", type=date.fromisoformat, default=date(2025, 4, 30))
    parser.add_argument("--scale", type=int, default=10)
    parser.add_argument("--output", type=Path, default=Path("gee-spike-result.json"))
    args = parser.parse_args()
    if args.start >= args.end:
        parser.error("--start must be before --end")

    geojson = json.loads(args.geojson.read_text(encoding="utf-8"))
    features = geojson.get("features", [])
    if len(features) != 1:
        parser.error("Provide exactly one authoritative parcel feature")
    geometry_type = features[0].get("geometry", {}).get("type")
    if geometry_type not in {"Polygon", "MultiPolygon"}:
        parser.error("Parcel geometry must be Polygon or MultiPolygon in GeoJSON EPSG:4326")
    ee.Initialize(project=args.project)
    parcel = ee.Feature(ee.Geometry(features[0]["geometry"]), features[0].get("properties", {}))
    collection = (
        ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
        .filterBounds(parcel.geometry())
        .filterDate(args.start.isoformat(), (args.end + timedelta(days=1)).isoformat())
        .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", 80))
    )
    count = collection.size().getInfo()
    if count == 0:
        raise SystemExit("No Sentinel-2 scenes matched; record this as a feasibility failure")

    ndvi = collection.map(cloud_mask)
    composite = ndvi.median()
    valid_mask = composite.mask().unmask(0, False).rename("valid_pixel_fraction")
    reduced = composite.addBands(valid_mask)
    stats = reduced.reduceRegions(
        collection=ee.FeatureCollection([parcel]), reducer=ee.Reducer.mean(), scale=args.scale
    ).getInfo()
    result = {
        "collection": "COPERNICUS/S2_SR_HARMONIZED",
        "date_start": args.start.isoformat(),
        "date_end": args.end.isoformat(),
        "scene_count": count,
        "scale_m": args.scale,
        "parcel_result": stats["features"][0]["properties"],
        "caveat": "Spike output only; verify CRS, cloud mask, coverage and values before use.",
    }
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
