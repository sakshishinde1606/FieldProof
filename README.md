# FieldProof

Explainable crop-insurance claim triage for analyst review. The score is ranking, not proof of fraud. This repository is in Week 1 scaffolding; the GEE feasibility spike must confirm imagery coverage before the proposed demo area/season is treated as viable.

## Local setup
1. Install Docker Compose and Python 3.12.
2. Create `.env` first by copying `.env.example` to `.env`, then change local demo secrets before sharing the machine or exposing ports. Compose reads these values.
3. Start services with docker compose up --build.
4. After the one-shot migration service completes and the API is ready, run docker compose exec api python -m app.cli seed-demo, then docker compose exec api python -m app.cli ingest-all-synthetic-observations.
5. Open API docs at http://localhost:8000/docs. Demo login defaults are in .env.example.

Compose runs a one-shot Alembic migration service after PostgreSQL is healthy and waits for it before starting the API and workers. Compose uses `cgr.dev/chainguard/minio:latest` for both MinIO services. A one-shot MinIO initialization service uses the bundled `mc` client to wait for MinIO and create the `fieldproof-evidence` bucket before the API and worker start. The API health check uses `/health`; `/ready` also verifies database connectivity.

Seed parcels and claims are synthetic and contain no claimant PII. Their geometries are illustrative only and must not be used for real Earth Engine analysis. Import authoritative parcel GeoJSON with parcel_ref and area_ha properties using docker compose exec api python -m app.cli import-geojson /data/path.geojson.

## Day 1 GEE spike
Authenticate Earth Engine through its supported local credential flow, then run:

python -m app.gee_spike --geojson <one-authoritative-parcel.geojson> --project <earth-engine-project-id> --start 2024-11-01 --end 2025-04-30

The script records matching scene count and parcel NDVI reduction. It is a feasibility check, not production ingestion; inspect cloud masking, scale, geometry CRS and valid-pixel interpretation before using results. See docs/PLAN.md checklist.

See AGENTS.md and docs for architecture, data contract, scoring and delivery plan.
The `ingest-all-synthetic-observations` command loads deterministic fixture observations for all 40 seeded parcels, including healthy-canopy-after-loss, observed NDVI-drop, legitimate weather-loss, and cloudy/missing-data profiles. It caches a batch response in MinIO and upserts observations into PostGIS. For a single parcel, run `docker compose exec api python -m app.cli ingest-observations --parcel-ref SYNTH-P-001`; repeated `--parcel-ref` options batch selected parcels. Re-running the same batch is idempotent. `--mode replay` requires the cached object and never reads the fixture file. Fixture mode is the default. For authoritative imported parcels only, configure GEE_PROJECT and use `--mode live` with `--start`/`--end` to run the Sentinel-2 reduceRegions batch; this requires Earth Engine credentials and is not used by tests or CI.
