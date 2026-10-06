# API Contract

Versioned routes use `/api/v1`. `/health` and `/ready` are root-level public checks. JSON uses UUID strings, ISO dates, UTC ISO-8601 timestamps, percentages 0-100 and GeoJSON EPSG:4326. Protected routes require Bearer JWT. FastAPI returns validation and route errors in its `detail` response field.

## Roles

Analyst and admin users can read claims, stored observations, assessments and claim audit history; append reviews; request assessments; download evidence PDFs and queue CSV exports; and read the synthetic benchmark. Health/readiness and token issuance are public. There are no user-management, global audit, or scoring-version activation routes in this slice.

## Endpoints

| Method/path | Role | Purpose |
|---|---|---|
| GET `/health`, `/ready` | public | Liveness and dependency readiness |
| POST `/api/v1/auth/token` | public | Issue JWT |
| GET `/api/v1/auth/me` | analyst/admin | Return the authenticated user |
| GET `/api/v1/claims` | analyst/admin | Paginated queue; filters status and latest assessment risk band; sorts by latest assessment score descending |
| GET `/api/v1/claims/{claim_id}` | analyst/admin | Claim, parcel GeoJSON, stored observations with coverage metadata, latest assessment and reviews |
| GET `/api/v1/claims/{claim_id}/assessments` | analyst/admin | Immutable assessment history with scoring and hash fields |
| GET `/api/v1/claims/{claim_id}/audit-events` | analyst/admin | Append-only audit history for the claim |
| POST `/api/v1/claims/{claim_id}/assessments` | analyst/admin | Queue a Celery assessment job; returns job_id and queued status |
| GET `/api/v1/jobs/{job_id}` | analyst/admin | Read job status, attempt count, error and result reference |
| GET/POST `/api/v1/claims/{claim_id}/reviews` | analyst/admin | Read review history or append a decision bound to a stored assessment |
| GET `/api/v1/claims/{claim_id}/evidence.pdf` | analyst/admin | Render a PDF from stored claim, assessment, flags and reviews |
| GET `/api/v1/claims/exports/claims.csv` | analyst/admin | Download the ranked queue, capped at 1,000 rows |
| GET `/api/v1/benchmarks/scenarios` | analyst/admin | Read the deterministic synthetic scenario benchmark |

## Shapes and behavior

Token response: `{access_token,token_type:bearer,expires_in}`. Queue accepts `status`, `risk_band` (`low`, `medium`, `high`, `critical`, or `insufficient_data`), `limit` (1-100), and an opaque integer cursor returned as `next_cursor`. It returns queue items with the latest stored assessment. Claim detail returns the claim, parcel, stored observations, latest assessment, reviews, and the disclaimer `Ranking for analyst review; not proof of fraud.`

Assessment history returns immutable assessment snapshots ordered newest first, including scoring version, configuration hash, input hash, component scores, flags, feature values, missing inputs, model version and cohort percentile. A review body is `{assessment_id,decision,notes}`; decisions are `clear`, `request_evidence`, and `field_visit_required`. Every review creates a `review.recorded` audit event in the same transaction.

Assessment requests create a durable `claim_assessment` JobRun before publishing its ID to Celery. `GET /api/v1/jobs/{job_id}` returns `{id,job_type,status,attempt,error_summary,output_ref}`; a succeeded assessment job includes `output_ref.assessment_id`. Terminal jobs expose an exception type and message in `error_summary`.

`GET /api/v1/claims/exports/claims.csv` downloads the ranked claim queue with optional `status` and `risk_band` filters, capped at 1,000 rows per response. `GET /api/v1/claims/{claim_id}/evidence.pdf` renders a Jinja2 and WeasyPrint report from stored rows. Demo observations are recorded fixture data, not live Sentinel-2 responses; the dashboard reads persisted data only.

Assessments below the configured confidence threshold use `risk_band: insufficient_data`; queue filters accept that band and the detail page shows the threshold and missing evidence.
