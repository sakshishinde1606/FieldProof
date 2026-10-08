# Isolated Sentinel-2 pilot

The pilot uses a separate Compose project, PostgreSQL database, MinIO volume and host ports. It does not use the development `fieldproof` database or volumes. Before starting, make sure these user-provided files exist on the host because the pilot override mounts `C:\fieldproof-private` read-only: `REAL-LUDHIANA-001-pilot.geojson` and `REAL-LUDHIANA-001-s2-validation.csv`. The independent validation report is optional for importing and is not mounted into the application. Copy `.env.pilot.example` to `.env.pilot`, then inspect the resolved configuration before starting:


```powershell
Copy-Item .env.pilot.example .env.pilot
docker compose -p fieldproof-pilot --env-file .env.pilot -f docker-compose.yml -f docker-compose.pilot.yml config
docker compose -p fieldproof-pilot --env-file .env.pilot -f docker-compose.yml -f docker-compose.pilot.yml up --build
```

The resolved configuration must show database `fieldproof_pilot`, user `fieldproof_pilot`, the `fieldproof_pilot_postgres_data` volume, the `fieldproof_pilot_minio_data` volume, API port `58000`, web port `53000`, and MinIO ports `59000` and `59001`. Do not run migrations until those values have been checked. Compose runs the migration service against the pilot database after this verification.

With the pilot stack running, import the approved parcel copy, recorded CSV observations, and synthetic claim:

```powershell
docker compose -p fieldproof-pilot --env-file .env.pilot -f docker-compose.yml -f docker-compose.pilot.yml exec api python -m app.cli import-pilot-parcel /pilot/REAL-LUDHIANA-001-pilot.geojson
docker compose -p fieldproof-pilot --env-file .env.pilot -f docker-compose.yml -f docker-compose.pilot.yml exec api python -m app.cli ingest-pilot-observations /pilot/REAL-LUDHIANA-001-s2-validation.csv --parcel-ref REAL-LUDHIANA-001
docker compose -p fieldproof-pilot --env-file .env.pilot -f docker-compose.yml -f docker-compose.pilot.yml exec api python -m app.cli seed-pilot-claim --parcel-ref REAL-LUDHIANA-001
docker compose -p fieldproof-pilot --env-file .env.pilot -f docker-compose.yml -f docker-compose.pilot.yml exec api python -m app.cli create-pilot-user
```

The pilot Compose override mounts the private pilot files read-only at `/pilot`. The importer stores source `sentinel2_pilot`, the original CSV rows in MinIO, and the collection, scene cloud filter, SCL mask, scale, image counts, coverage, mean and median NDVI in each observation's provenance metadata. Duplicate parcel windows are rejected.

The claim's 90% loss is synthetic and is not verified ground truth. NDVI is a satellite observation and is never interpreted as a crop-loss percentage. The existing deterministic scoring engine is reused unchanged; an assessment remains a ranking signal for analyst review.

## Independent Sentinel-2 validation

The one-parcel Earth Engine query was independently rerun for `REAL-LUDHIANA-001` using the original GeoJSON. The report was written outside the repository to `C:\fieldproof-private\REAL-LUDHIANA-001-s2-independent-validation.json`. The query used `COPERNICUS/S2_SR_HARMONIZED`. Date windows are inclusive as shown below (Earth Engine was queried with the following day as the exclusive end). Counts below distinguish all scenes intersecting the parcel from scenes retained by the scene-level cloud filter.

| Window | Scenes before cloud filter | Scenes retained | Acquisition dates (UTC) | Valid-pixel coverage | Mean NDVI of median composite | Median NDVI of median composite |
| --- | ---: | ---: | --- | ---: | ---: | ---: |
| Pre-loss, 2024-12-18 to 2025-01-17 | 6 | 3 | 2024-12-22, 2025-01-06, 2025-01-16 | 100% | 0.140200401193 | 0.135911810334 |
| Post-loss, 2025-01-19 to 2025-02-18 | 6 | 5 | 2025-01-26, 2025-01-31, 2025-02-05, 2025-02-10, 2025-02-15 | 100% | 0.161099717068 | 0.157221762670 |

The query retained scenes with `CLOUDY_PIXEL_PERCENTAGE < 80`. For each scene, it calculated NDVI as `(B8 - B4) / (B8 + B4)` and masked pixels whose Scene Classification Layer (SCL) values were 3 (cloud shadow), 8 (cloud, medium probability), 9 (cloud, high probability), 10 (cirrus), or 11 (snow/ice). It formed a per-pixel median composite from the remaining scene NDVI images, then calculated the parcel-wide mean and median of that composite at 10 m scale. Valid-pixel coverage is the parcel-area mean of a binary mask indicating whether each pixel had at least one valid masked NDVI observation in the window. Both reductions used the parcel geometry, `maxPixels=10,000,000`, and `bestEffort=false`.

The independent output reproduces the stored CSV summary to very small floating-point differences: pre-loss mean and median absolute differences were approximately `1.93e-10` and `3.34e-10`; post-loss differences were approximately `6.80e-11` and `3.30e-10`. The independently queried scene dates and IDs establish which scenes were returned by this rerun. The original CSV contains counts and summary values but no acquisition dates or scene IDs, so it does not itself preserve historical per-scene provenance. The close match verifies the statistics against a repeat query; it does not retroactively add the missing scene list to the original CSV.

Mean NDVI increased by approximately `0.020899316` from the pre-loss to post-loss composite. That increase does not independently establish that crop damage was absent: NDVI is an indirect vegetation observation affected by crop stage, weather, management, cloud masking, and the selected dates. The associated 90% claimed-loss value belongs to a synthetic claim and is not verified ground truth. These satellite statistics are evidence for analyst review, not a direct crop-loss measurement.

Open the pilot dashboard at `http://localhost:53000` and sign in with the local demo only credentials in `.env.pilot`. After the worker completes an assessment, inspect `GET /api/v1/claims/{claim_id}/audit-events` in the API at `http://localhost:58000/docs` and verify the `assessment.created` event. The claim detail page labels each pilot observation and shows its provenance. Its PDF lists the stored observation windows, source, NDVI summaries, coverage and provenance.
