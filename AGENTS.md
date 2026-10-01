# FieldProof Engineering Guide

## Product boundary
FieldProof output is ranking, not proof of fraud. It prioritizes claims for analyst verification; it does not decide fraud or indemnity. The dashboard never calls live GEE. Every assessment must be reproducible from stored features plus its immutable scoring version/configuration hash.

## Stack
- Python 3.12: FastAPI, SQLAlchemy 2, Alembic, Pydantic, JWT and role-based access.
- PostgreSQL 16 + PostGIS; Redis + Celery; MinIO/S3.
- Earth Engine batch adapter: Sentinel-2 SR Harmonized, cloud masking, NDVI composites and parcel zonal statistics. Weather is optional after Sentinel-2 works.
- React, TypeScript, Vite, TanStack Query, Tailwind, MapLibre GL JS, Recharts; Jinja2 PDF and CSV exports; Docker Compose; GitHub Actions.

## Conventions and commands
Keep API, domain/scoring, persistence, ingestion, workers and UI separate. Keep GEE behind a batch adapter with fixture/replay mode. Use typed schemas, UTC timestamps, migrations, stable IDs, structured logs, explicit feature units and CRS. Cache raw GEE responses in MinIO and derived observations in PostGIS. Demo data contains no claimant PII. Missing data is not zero risk.

Install Python dependencies with python -m pip install -e "backend[dev]". Planned commands: docker compose up --build (Compose initializes the `fieldproof-evidence` MinIO bucket before API/worker start); docker compose exec api alembic upgrade head; docker compose exec api python -m app.cli seed-demo; ruff check backend; ruff format --check backend; python -m pytest backend/tests. The API `/health` check is container liveness; `/ready` checks database connectivity. Frontend checks: npm run lint, npm test, npm run build, npm run test:e2e (Playwright Chromium). CI runs lint, tests, frontend checks/build and Docker builds. Tests and demo support GEE fixture/replay; no live Earth Engine calls in CI.

## Scope
One region, crop and season. Proposed wheat in Ludhiana, Punjab, rabi 2024–25 pending the Day 1 imagery spike. Target 40–60 parcels and 100–150 synthetic claims. Excludes real claimant data, PMFBY integration, nationwide coverage, multiple crops/regions, deep-learning classification, Kubernetes and mobile apps.
Day 5 ingestion command: docker compose exec api python -m app.cli ingest-observations --parcel-ref SYNTH-P-001 reads a deterministic fixture, caches the raw response in MinIO, and upserts observations by parcel, window, and source. Use --mode replay to require a cached response. Day 7 accepts repeated --parcel-ref values for a batch; fixture mode uses the full fixture range when dates are omitted.
Day 6 live mode is opt-in: pass --mode live with --start and --end after configuring GEE_PROJECT (and valid Earth Engine credentials). It filters COPERNICUS/S2_SR_HARMONIZED by parcel and CLOUDY_PIXEL_PERCENTAGE, masks SCL cloud-shadow/cloud/cirrus/snow classes, computes a median NDVI composite, and stores image count plus valid-pixel percentage in the cached response metadata. An empty window is persisted with null NDVI, zero valid-pixel coverage, zero image count, and `empty_window: true`; fixture remains the default and CI must not call live GEE.
Day 7 batch ingestion uses one deterministic idempotency key for parcel refs, date window, mode and GEE configuration. Live batches use `reduceRegions` at the configured scale and CRS; raw batch responses are cached under `gee/raw/<source>/batch/<idempotency-key>.json`. Re-running a completed batch reads the cached `JobRun` result and does not insert duplicate observations. Per-parcel failures are stored in `job_runs.output_ref.failed_parcels`; other parcels continue.
Day 8 claim reads use GET /api/v1/claims and GET /api/v1/claims/{claim_id}. Analyst and admin roles can read. The queue filters by claim status and latest assessment risk band and sorts by latest assessment score descending. Claim detail returns stored claim, parcel GeoJSON, observations with persisted coverage metadata, and the latest assessment flags; it never calls live GEE.

The frontend lives in frontend/ and uses Vite for local development (npm install, npm run dev) with /api proxied to the API. The Compose web service builds the frontend and serves the single page app through nginx, proxying /api/ to the API service on port 3000.

Scoring rules live in `backend/app/scoring_v1.yaml` and are evaluated by the pure deterministic service in `backend/app/services/scoring.py`. Persist each result with its scoring version, configuration hash and canonical input hash. Missing or low-quality observations reduce confidence and make affected components unavailable; they must never be treated as zero risk.
Assessment and audit history are append-only. Create a new assessment row for each requested reassessment, preserve its input/configuration hashes, and add an audit event in the same database transaction.
Assessment work is queued through durable `job_runs` before Celery publication. Workers append the assessment and audit event transactionally, then store the assessment ID in the job output. Review actions must reference an assessment belonging to the same claim and append a `review.recorded` audit event in the request transaction.
Day 15 scoring compares nearby parcel claims within 10 km in the Ludhiana projected CRS. The neighborhood component is unavailable below the YAML minimum cohort size; missing and low-quality evidence lowers confidence and remains unavailable rather than becoming zero risk.
Day 16 adds a fixed-seed Isolation Forest over area ratio and claimed loss percentage. It is unavailable below its configured complete cohort minimum, and the stored assessment includes the anomaly percentile, model version and per-feature deviations. Benchmark archetypes are labeled synthetic scenario results and carry no fraud labels.
Day 17 exports the stored claim evidence to a Jinja2-rendered PDF and exports the ranked queue as CSV. Field-visit decisions remain append-only review records with a matching audit event. Feature freeze begins after Day 17; further feature work is out of scope.
Day 18 job logs include stable event, job ID, attempt, terminal state and error type fields. Completed assessment jobs return their stored result on delivery replay; observation batch ingestion uses its deterministic job key and observation conflict key for idempotent retries.
Day 19 optional PostGIS integration tests use `FIELDPROOF_TEST_DATABASE_URL` and skip when no database is configured or reachable. Fixture replay tests remain offline and must never initialize live Earth Engine.
Day 20 frontend browser coverage uses mocked API replies to exercise login, the claim queue, claim detail, and an audited field-visit review without requiring live services. Run it with `cd frontend; npm run test:e2e`.
