# Four-Week Plan

One developer, 25–30 focused hours/week, five workdays/week. Scope: one region/crop/season, 40–60 parcels, 100–150 synthetic claims. Proposed wheat in Ludhiana, Punjab, rabi 2024–25 awaits imagery verification. Feature freeze at end of Day 17.

## Current status (Week 1)
Planning docs, Compose services (including MinIO evidence-bucket initialization and API health check), backend image ignore rules, FastAPI/JWT skeleton, SQLAlchemy schema, Alembic initial migration, deterministic synthetic seed/import commands, Day 5 fixture/replay adapter with MinIO raw cache and observation upsert, Day 6 live Sentinel-2 adapter path, Day 7 batch reduceRegions ingestion with JobRun idempotency, initial scoring YAML and one-parcel GEE spike script are scaffolded. The live path has mocked Earth Engine coverage tests; authoritative parcel GeoJSON, Earth Engine project/auth, and a real imagery run are still needed. Synthetic seed geometries are illustrative only and are not suitable GEE inputs. Backend unit tests cover fixture/replay, mocked live GEE, batch reduceRegions and partial failure behavior; Ruff lint/format and offline Alembic SQL generation pass. Docker is unavailable in this environment, so Compose validation, image builds, and container-backed migration/seed validation remain pending. Live MinIO, PostGIS, and Earth Engine execution remain untested.

Compose MinIO images now come from Chainguard at `cgr.dev/chainguard/minio:latest`.

| Day | Work | Exit criterion |
|---|---|---|
| 1 | GEE spike, boundaries/CRS, one-parcel pipeline | Checklist and go/no-go recorded |
| 2 | Repo, Compose, config and health | DB/PostGIS, Redis, MinIO with evidence bucket, API health, worker and scheduler start; web service awaits frontend scaffolding |
| 3 | Models, migration, GeoJSON validation | Migration and parcel import work |
| 4 | JWT roles, synthetic seed and API | Permissions work; no PII |
| 5 | Fixture/replay adapter, MinIO cache, observation upsert | ingest-observations stores fixture raw JSON in MinIO and upserts PostGIS observations; reruns are idempotent |
| 6 | Real GEE filter, mask, NDVI composite | One parcel fetched with coverage metadata (implemented; live credentials/run pending) |
| 7 | reduceRegions batch, CRS/scale, retry/idempotency | Batch cached and persisted; reruns do not duplicate rows; failed parcels are recorded |
| 8 | Claim queue/detail API | Seeded evidence response works |
| 9 | Frontend/auth/queue | Analyst sees claims from API |
| 10 | MapLibre parcel map/detail | Selected parcel renders |
| 11 | NDVI timeline/loss marker/coverage | Stored series charts without live GEE |
| 12 | Integrity and canopy rules | Deterministic explainable flags |
| 13 | Assessment history/audit base | Immutable versioned reassessment (implemented; DB migration validation pending live database) |
| 14 | Celery assessment/review | DB-to-UI vertical slice (implemented; service-backed Compose run pending) |
| 15 | Neighborhood/missingness confidence | Sparse data lowers confidence visibly (implemented; nearby cohort uses the configured 10 km radius and is unavailable below minimum) |
| 16 | Isolation Forest/benchmark skeleton | Fixed-seed output/explanation persists (implemented; synthetic archetype skeleton added, no fraud labels) |
| 17 | Review/audit/PDF/CSV minimums | Field-visit decision audited; freeze starts (PDF evidence and CSV queue exports implemented; feature freeze begins after this day) |
| 18 | Frozen scope, retry/idempotency/logging | Repeated jobs do not duplicate data (assessment lifecycle logs and replay checks implemented) |
| 19 | Backend/PostGIS/GEE fixture tests | Replay needs no live GEE (fixture replay coverage is offline; optional PostGIS smoke test skips without `FIELDPROOF_TEST_DATABASE_URL`) |
| 20 | Frontend checks and Playwright flow | Queue-to-case-to-review passes (implemented; mocked Microsoft Edge run passes) |
| 21 | Scenario metrics and ablation | Precision@K, recall@K, top-decile lift, missing rate and ablation labeled synthetic (implemented and displayed on the queue dashboard) |
| 22 | GitHub Actions | Lint/tests/build/Docker pass (implemented; backend job applies migrations against PostGIS before tests) |
| 23 | Readiness/auth/report/export hardening | Operator diagnoses job/dependency failures (implemented; readiness checks DB/Redis/MinIO, auth bounds and export cap are tested) |
| 24 | Clean-machine Compose, seed/process/docs | Demo runs without manual DB edits (documented seed and ingest commands; image includes WeasyPrint libraries) |
| 25 | Rehearsal and blocker fixes | Full demo narrative completes (script in `docs/DEMO.md`) |

## Day 1 GEE spike checklist
- [ ] Confirm representative Ludhiana wheat parcel boundaries, source and CRS.
- [ ] Verify COPERNICUS/S2_SR_HARMONIZED usable dates over rabi 2024–25 sample parcels.
- [ ] Test cloud/cirrus masking and NDVI on known acquisitions; inspect against imagery.
- [ ] Test candidate loss-window composites; record counts, coverage and empty-window behavior.
- [ ] Run reduceRegions on one parcel and a batch; verify scale, CRS, reducer and area interpretation.
- [ ] Estimate latency/quota/payload; verify MinIO raw cache and PostGIS normalized output.
- [ ] Record authentication/setup, reproducible command, fixture and fixture-only fallback.
- [ ] Decide go/no-go from observed imagery. If inadequate, list alternatives for approval; do not silently change scope.

## Must ship
Sentinel-2 NDVI batch/cache; PostGIS observations; versioned explainable score/bands/flags/confidence; queue/map/time series/evidence; reviews/audit; PDF/CSV; Compose, migrations, synthetic seed, auth, tests, CI, clean-machine demo.

## Optional after core works
Weather corroboration, review analytics, dynamic NDVI raster/time slider, Sentinel-1 fallback.

## Open questions / risks
- Usable image cadence/cloud coverage is unknown until Day 1.
- Boundary source/redistribution rights, CRS and area method need confirmation.
- Policy chronology without actual policy terms may only support illustrative synthetic checks.
- Wheat loss windows and NDVI thresholds need tuning and provisional labels.
- Define weight renormalization and minimum evidence for insufficient_data.
- 40–60 parcels may be too few for neighborhood/Isolation Forest stability; mark unavailable below minimum.
- GEE credentials, quota, terms and outages make fixture replay essential.
- Scenario metrics measure synthetic scenarios, not real-world fraud accuracy.
- Keep PDF/storage simple; optional items are first cuts under time pressure.
- Set token lifetime, password policy, export/retention limits and analyst job permissions before implementation.
Day 5 implementation status: the fixture/replay adapter, MinIO raw cache, and PostGIS observation upsert are implemented.
Day 6 implementation status: the adapter's opt-in live mode filters Sentinel-2 SR Harmonized imagery, masks SCL cloud/cirrus classes, computes a median NDVI loss-window composite, and returns image-count and valid-pixel coverage metadata. Empty windows produce an explicit missing observation. Mocked Earth Engine tests pass; live Earth Engine credentials, imagery, MinIO, and PostGIS execution remain untested because no live services are available.
Day 7 implementation status: fixture and live batch ingestion now cache one batch response, use `reduceRegions` with configured scale/CRS, upsert normalized observations for each successful parcel, retry fetches, and persist deterministic `JobRun` output. Completed reruns are idempotent, and parcel-level failures are retained in job output without aborting successful parcels.
Day 8 implementation status: analyst/admin claim queue and detail reads are implemented. The queue supports status and risk-band filters, pagination, and descending risk-score ordering. Detail returns the claim, parcel GeoJSON, persisted observations and coverage metadata, plus the latest assessment and rule flags without making live GEE calls. API tests cover queue filtering, evidence serialization, and role checks.
Day 9 implementation status: a React/TypeScript/Vite/Tailwind frontend provides JWT login, protected routes and an analyst claim queue backed by GET /api/v1/claims. The queue supports status and risk-band filters, cursor pagination and displays the server-ranked score and band. Compose now builds a web service with nginx API proxying; Vitest covers login and queue rendering/filter requests.

Day 10 implementation status: the frontend now links queue items to a protected claim detail route, renders stored parcel GeoJSON in MapLibre, and keeps map data sourced from the API response.
Day 11 implementation status: claim detail renders the persisted NDVI observation series, loss-date marker, valid-pixel coverage and clear-image counts without live GEE calls.
Day 12 implementation status: a deterministic YAML-driven scorer evaluates claim integrity and canopy-loss mismatch. Flags store their input values, configured threshold and explanation; missing or low-coverage observations reduce confidence and remove the unavailable component from scoring.
Day 13 implementation status: assessment persistence appends each result with input and configuration hashes and records an assessment.created audit event in the same transaction. Assessment and audit rows reject database UPDATE/DELETE; claim APIs expose assessment and audit history. Existing assessments receive a legacy-unavailable configuration hash during migration.
Day 14 implementation status: analysts can queue a durable Celery assessment job and inspect its status. The worker records the assessment and audit event transactionally, then attaches the result ID to the job. Claim detail shows score, confidence, version and hashes, detailed flags, missing evidence, and review history; analysts can append clear, request_evidence or field_visit_required decisions, each tied to the displayed assessment and recorded in audit history.
Day 18 implementation status: assessment workers emit structured lifecycle events and terminal redelivery returns the stored result without rerunning scoring. Observation batch reruns retain their deterministic job key, unique-window upsert and no-write completed-job replay. Unit tests verify assessment redelivery and observation batch replay; live queue/database concurrency remains pending integration services.
Day 19 implementation status: PostGIS coverage checks geographic-to-projected transformation and neighborhood distance when a test database URL is configured, otherwise it skips. Existing API tests exercise claim reads, review audit writes, role checks and validation through FastAPI's test client. Fixture/replay tests run against in-memory cache and deterministic JSON fixtures without Earth Engine credentials or live GEE.
Day 19 follow-up: the API suite also checks export authorization, while fixture replay explicitly fails the test if a cached replay attempts to initialize Earth Engine.
Day 20 implementation status: frontend unit tests, lint and production build pass. A Playwright flow uses mocked authentication, queue, detail and review API responses to log in, open a seeded-style case, and record a field-visit review; Microsoft Edge is used because the bundled browser download is unavailable behind the local registry certificate. Vitest and ESLint exclude Playwright specs/output.
Day 21 implementation status: python -m app.benchmark evaluates all 100 deterministic claims produced by seed-demo through the production scorer and fixed-seed Isolation Forest. Review priority is a synthetic analyst-verification target, never a fraud label. Missing canopy evidence remains unavailable and lowers confidence. The analyst/admin API and queue dashboard show metrics, scenario rankings, missing components and ablation with the not-real-world-accuracy disclaimer. The report groups the four seeded archetypes and reports the resulting precision@3, recall@3, top-decile lift, missing-data rate and component ablation. See docs/BENCHMARK.md for definitions and limitations.

Missing-data correction: scoring version 2024-25.2 marks neighborhood or Isolation Forest components unavailable when required target/cohort features are absent, renormalizes available weights, and assigns `insufficient_data` below the configured 50% confidence threshold. The dashboard uses the matching Isolation Forest anomaly wording. Deterministic GEE fixture profiles and `ingest-all-synthetic-observations` now cover all 40 seeded parcels, including cloudy/missing cases. Backend and frontend tests cover these changes.
Day 24 clean-machine demo: README documents copying `.env.example` to `.env`, starting Compose, running idempotent `seed-demo`, and running `ingest-all-synthetic-observations`. `seed-demo` creates the demo administrator, parcels, and claims; the backend Dockerfile installs the system libraries required by WeasyPrint. Compose syntax was checked; the in-container PDF export and live Docker-stack rehearsal are pending Docker Engine access.
Day 25 rehearsal: `docs/DEMO.md` provides the analyst demo script from queue through review, audit, PDF, CSV, and benchmark. The script labels the benchmark as synthetic scenario results, not real-world fraud accuracy, and records fixture, synthetic parcel, and environment limitations.
