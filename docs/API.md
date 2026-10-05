# API Contract (planned)

Base path /api/v1. JSON uses UUID strings, ISO dates, UTC ISO-8601 timestamps, percentages 0–100 and GeoJSON EPSG:4326. Protected routes require Bearer JWT. Error envelope: {error:{code,message,request_id,details}}.

## Roles
Analyst: read claims/parcels/observations/assessments/audit; append reviews; request assessment/report jobs; download authorized artifacts. Admin: analyst permissions plus manage users, import demo data, activate validated scoring versions, trigger ingestion and inspect job failures. Health/readiness are public. Enforce permissions server-side.

## Endpoints
| Method/path | Role | Purpose |
|---|---|---|
| GET /health, /ready | public | Liveness/readiness |
| POST /auth/token | public | Issue JWT |
| GET /claims | analyst/admin | Paginated queue; filters status and latest assessment risk band; sorts by latest assessment score descending |
| GET /claims/{claim_id} | analyst/admin | Claim, parcel GeoJSON, stored NDVI observations with coverage metadata, latest assessment and flags |
| GET /claims/{claim_id}/assessments | analyst/admin | Immutable assessment history, including scoring version and input/configuration hashes |
| GET /claims/{claim_id}/audit-events | analyst/admin | Append-only audit history for the claim |
| POST /claims/{claim_id}/assessments | analyst/admin | Queue a Celery assessment job; returns job_id and queued status |
| GET /jobs/{job_id} | analyst/admin | Read assessment job status, attempt count, error and result reference |
| GET/POST /claims/{claim_id}/reviews | analyst/admin | Read review history or append a decision bound to a stored assessment |
| GET /claims/{claim_id}/evidence | analyst | Flags/features/missing inputs/stored observations |
| GET /parcels/{parcel_id}; GET /parcels/{parcel_id}/observations | analyst | GeoJSON and stored series; no GEE call |
| POST /claims/{claim_id}/assessments; GET /assessments/{assessment_id} | analyst | Queue assessment (202); retrieve immutable result |
| POST/GET /claims/{claim_id}/reviews | analyst | Append review and read history |
| POST /jobs/observations; GET /jobs/{job_id} | admin/analyst | Queue batch and inspect status/retries |
| GET /audit-events | analyst | Filtered audit trail |
| POST /claims/{claim_id}/reports; GET /reports/{report_id} | analyst | Queue/download PDF |
| GET /exports/claims.csv | analyst | Filtered, audited CSV |
| GET/POST/PATCH /admin/users | admin | User management |
| GET /admin/scoring-versions; POST /admin/scoring-versions/{version}/activate | admin | Inspect/activate config, audited |
| GET /benchmarks/latest | analyst | Synthetic benchmark, clearly labeled |

## Shapes
Token response: {access_token,token_type:bearer,expires_in}. Queue accepts status, risk_band (low, medium, high, critical, or insufficient_data), limit (1-100), and an opaque integer cursor returned as next_cursor. It returns {items:[{id,policy_ref,parcel_id,district,claimed_crop,loss_date,claim_date,status,latest_assessment:{id,score,risk_band,confidence,scoring_version,assessed_at}}],next_cursor}. Claim detail returns {claim,parcel:{id,parcel_ref,geometry,area_ha,district,crop,season},assessment:{id,score,risk_band,confidence,component_scores,flags,feature_values,missing_inputs,scoring_version,config_hash,input_hash},observations:[{window_start,window_end,source,composite_id,mean_ndvi,valid_pixel_pct,cloud_free_obs_count,coverage_metadata}],disclaimer}. Assessment history returns the same immutable assessment shape ordered newest first. The claim audit route returns event IDs, actor, type, timestamp and event details. The disclaimer is “Ranking for analyst review; not proof of fraud.” Claim detail reads only persisted database rows and cached observation metadata.

Review POST body: {assessment_id,decision,notes}; decisions clear/request_evidence/field_visit_required; 201 returns IDs and timestamp. Observation job body: {parcel_ids,window_start,window_end,source_mode:fixture|gee}; 202 returns {job_id,status}. Assessment/report requests are asynchronous too. Dashboard reads persisted data only. Set pagination/date/export limits and token lifetime before production use.

Assessment requests create a durable `claim_assessment` JobRun before publishing its ID to Celery. GET /jobs/{job_id} returns {id,job_type,status,attempt,error_summary,output_ref}; a succeeded assessment job includes output_ref.assessment_id. Review POST body is {assessment_id,decision,notes}; the assessment must belong to the claim. Every review creates a `review.recorded` audit event in the same transaction.
`GET /api/v1/claims/exports/claims.csv` downloads the ranked claim queue with optional `status` and `risk_band` filters, capped at 1,000 rows per response. `GET /api/v1/claims/{claim_id}/evidence.pdf` downloads a Jinja2-rendered evidence report for the stored claim, assessment, flags and reviews. Both require analyst or admin access.

`/ready` checks PostgreSQL, Redis and the MinIO evidence bucket. It returns HTTP 503 with a component-by-component error object when a dependency is unavailable. Terminal jobs expose an exception type and message in `error_summary`.

Assessments below the configured confidence threshold use `risk_band: insufficient_data`; queue filters accept that band. The detail page shows the threshold and missing evidence.
