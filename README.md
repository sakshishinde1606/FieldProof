# FieldProof

Explainable crop-insurance claim triage for analyst review. The score is ranking, not proof of fraud. The repository includes a synthetic demo and an isolated Sentinel-2 pilot for one Ludhiana parcel. An independent Earth Engine rerun reproduced the pilot's stored NDVI summary values; see [docs/PILOT.md](docs/PILOT.md) for the scene dates, processing details, and provenance limits. This pilot does not validate crop-loss ground truth or establish operational scoring accuracy.

## Limitations

- The demo uses recorded fixture observations instead of live Sentinel-2 data.
- Parcel boundaries and claims are illustrative synthetic data, not authoritative real-world parcels or claimant records.
- Benchmark results are synthetic scenario results, not real-world fraud accuracy.
- Scores rank claims for analyst review; they are not proof of fraud and do not decide indemnity.

## Local setup
1. Install Docker Compose and Python 3.12.
2. Create `.env` first by copying `.env.example` to `.env`, then change local demo secrets before sharing the machine or exposing ports. Compose reads these values.
3. Start services with docker compose up --build.
4. After the one-shot migration service completes and the API is ready, create the demo records and evidence:
   ```text
   docker compose exec api python -m app.cli seed-demo
   docker compose exec api python -m app.cli ingest-all-synthetic-observations
   ```
   `seed-demo` is idempotent and creates the demo admin user, 40 synthetic parcels, and 100 synthetic claims. It uses `DEMO_ADMIN_EMAIL` and `DEMO_ADMIN_PASSWORD` from `.env`.
5. Open the dashboard at http://localhost:3000. The API docs are at http://localhost:8000/docs.

Compose runs a one-shot Alembic migration service after PostgreSQL is healthy and waits for it before starting the API and workers. Compose uses `cgr.dev/chainguard/minio:latest` for both MinIO services. A one-shot MinIO initialization service uses the bundled `mc` client to wait for MinIO and create the `fieldproof-evidence` bucket before the API and worker start. The API health check uses `/health`; `/ready` also verifies database connectivity.

Seed parcels and claims are synthetic and contain no claimant PII. Their geometries are illustrative only and must not be used for real Earth Engine analysis. Import authoritative parcel GeoJSON with parcel_ref and area_ha properties using docker compose exec api python -m app.cli import-geojson /data/path.geojson.

## Demo login

Copy `.env.example` to `.env` before starting Compose. The seeded demo administrator uses the values in `.env`:

```text
Email:    admin@example.test
Password: change-me  (local demo only)
```

Change these values in `.env` before sharing the machine or exposing the services. After logging in, open the queue, select a claim, run an assessment, record a review, and use the PDF and CSV download actions. The score is ranking for analyst review, not proof of fraud.

## Day 1 GEE spike
Authenticate Earth Engine through its supported local credential flow, then run:

python -m app.gee_spike --geojson <one-authoritative-parcel.geojson> --project <earth-engine-project-id> --start 2024-11-01 --end 2025-04-30

The script records matching scene count and parcel NDVI reduction. It is a feasibility check, not production ingestion; inspect cloud masking, scale, geometry CRS and valid-pixel interpretation before using results. See docs/PLAN.md checklist.

See AGENTS.md and docs for architecture, data contract, scoring and delivery plan.

## Isolated Sentinel-2 pilot

The recorded Earth Engine pilot runs in a separate Compose project and database. Follow [docs/PILOT.md](docs/PILOT.md) and inspect the resolved pilot Compose configuration before allowing its migration service to run. The pilot uses the `sentinel2_pilot` observation source and keeps the original CSV provenance in MinIO and PostGIS. The synthetic 90% claim is not verified ground truth, and NDVI is not a crop-loss percentage.
The `ingest-all-synthetic-observations` command loads deterministic fixture observations for all 40 seeded parcels, including healthy-canopy-after-loss, observed NDVI-drop, legitimate weather-loss, and cloudy/missing-data profiles. It caches a batch response in MinIO and upserts observations into PostGIS. For a single parcel, run `docker compose exec api python -m app.cli ingest-observations --parcel-ref SYNTH-P-001`; repeated `--parcel-ref` options batch selected parcels. Re-running the same batch is idempotent. `--mode replay` requires the cached object and never reads the fixture file. Fixture mode is the default. For authoritative imported parcels only, configure GEE_PROJECT and use `--mode live` with `--start`/`--end` to run the Sentinel-2 reduceRegions batch; this requires Earth Engine credentials and is not used by tests or CI.

## Deployment

For the recommended zero-cost two-site split, run Claim Verifier on an Oracle Always Free Ampere VM and deploy FieldProof with the Render Blueprint, Supabase PostgreSQL/PostGIS, Upstash Redis, and Cloudflare R2. See [docs/RENDER.md](docs/RENDER.md). The Render deployment keeps Docker Compose unchanged by making eager Celery execution opt-in through `CELERY_TASK_ALWAYS_EAGER`.

FieldProof can also run alone on Oracle using the overlay in [deploy/oracle/README.md](deploy/oracle/README.md). Oracle's current Always Free Ampere allowance is 2 OCPUs / 12 GB, so sharing that VM with Claim Verifier's CPU-heavy inference stack is not recommended.
