# Architecture

## Components and data flow
A scheduled or admin-triggered batch job enters Redis/Celery. A worker calls the GEE adapter, filters Sentinel-2 SR Harmonized imagery, masks clouds, computes NDVI composites, and reduces parcel geometries. In the demo and CI, the adapter reads recorded fixture JSON rather than live Sentinel-2 responses. Raw responses are cached in MinIO; normalized observations are stored in PostGIS. Claims and boundaries enter through validated imports. Assessment reads stored claims/observations, computes versioned features and rules plus a bounded Isolation Forest component, then persists an immutable result. FastAPI serves queue, case evidence, reviews, audit and exports. React consumes the API and persisted observations only; it never calls GEE.

Weather (CHIRPS or ERA5-Land) is optional after Sentinel-2 works, behind the same batch/cache/persistence pattern.

Compose uses Chainguard's `cgr.dev/chainguard/minio:latest` image for both MinIO services.

Docker Compose runs PostGIS, Redis, MinIO, a one-shot `minio-init` container, the API, Celery worker, and scheduler. `minio-init` waits for MinIO, then creates the persistent `fieldproof-evidence` bucket idempotently; API and worker services wait for that setup job to complete. The API container reports healthy after its `/health` endpoint responds. `backend/.dockerignore` excludes local environments, credentials, Git metadata, and Python/test caches from the image build context.

## System diagram
```mermaid
flowchart LR
  GEE[Earth Engine Sentinel-2 batch] --> AD[GEE adapter: cloud mask, NDVI, reduceRegions]
  S[Scheduler or admin request] --> Q[Redis and Celery worker]
  Q --> AD
  AD --> M[(MinIO raw responses and snapshots)]
  AD --> DB[(PostgreSQL and PostGIS observations)]
  C[Claims and GeoJSON import] --> DB
  DB --> E[Assessment and versioned scoring]
  E --> DB
  DB --> API[FastAPI]
  API --> WEB[React and MapLibre dashboard]
  API --> R[PDF and CSV]
  API --> AU[(Audit events)]
```

## Repository tree
```text
.
├── AGENTS.md
├── docker-compose.yml
├── backend/
│   ├── app/ (api, core, db, models, schemas, services, worker)
│   ├── app/versions/ (Alembic migrations)
│   ├── app/scoring_v1.yaml
│   ├── app/gee_spike.py
│   └── tests/
├── data/README.md (optional imported GeoJSON; demo seed generated in code)
└── docs/ (ARCHITECTURE, DATA_MODEL, API, SCORING, PLAN)
```

The dashboard only reads persisted data. It never waits on a live Earth Engine request during normal use. The Week 1 seed creates 40 illustrative synthetic parcel shapes and 100 synthetic claims; those shapes are not authoritative and must not be sent to GEE.
The default synthetic fixture maps all 40 seeded parcels to deterministic six-window archetype profiles: healthy canopy after claimed total loss, observed NDVI drop, legitimate weather loss, or cloudy/missing evidence. Run `python -m app.cli ingest-all-synthetic-observations` after `seed-demo` to populate the full demo queue. The Day 5 fixture/replay adapter writes canonical raw JSON responses under gee/raw/<source>/<parcel>/<window>.json in MinIO. Fixture mode populates a missing object from data/fixtures/gee/parcel-observations.json; replay mode reads only the cached object and fails on a cache miss. Opt-in live mode uses COPERNICUS/S2_SR_HARMONIZED, filters by parcel/date/cloud percentage, masks SCL cloud-shadow/cloud/cirrus/snow classes, and writes a median NDVI loss-window composite with image count and valid-pixel percentage metadata. Empty windows are retained as missing NDVI observations with explicit empty-window metadata. Parsed observations are upserted into PostGIS using the existing parcel/window/source unique key, so rerunning a batch updates the same rows without duplicates. The dashboard and normal API path consume stored observations and never call GEE.
Day 7 batch ingestion groups parcel geometries into one `FeatureCollection`, computes the masked NDVI composite once, and calls `reduceRegions` with explicit `scale` and `crs`. The raw batch response is cached under a deterministic batch key. A `JobRun` stores attempts, output/cache references, and any failed parcel refs; successful parcels are persisted independently using the observation unique key, and a completed idempotency key short-circuits reruns.
