# Data Model

PostgreSQL 16 with PostGIS. UUID primary keys, UTC timestamptz, GeoJSON interchange in EPSG:4326. Transform parcel geometries to a documented projected CRS for area calculations; exact CRS/method remain open until boundary inspection.

| Table | Columns and types | Constraints and indexes |
|---|---|---|
| users | id uuid PK; email citext; password_hash/display_name/role text; is_active boolean; timestamps | Unique email; role CHECK analyst/admin; index role,is_active |
| parcels | id uuid PK; parcel_ref text; geom geometry(MultiPolygon,4326); area_ha numeric(12,4); district/crop/season text; metadata jsonb; timestamps | Unique parcel_ref; area > 0; non-null geometry; GiST geom; import validation checks valid non-empty Polygon/MultiPolygon input; district,crop,season index |
| claims | id uuid PK; policy_ref/claimed_crop/status text; parcel_id uuid FK; loss_date/claim_date date; claimed_area_ha numeric(12,4); claimed_loss_pct numeric(5,2); optional source_ref text; metadata jsonb; timestamps | FK RESTRICT; area > 0; loss pct 0–100; status CHECK submitted/under_review/closed/withdrawn; parcel_id,loss_date; status,claim_date; policy_ref indexes. Duplicate policy refs allowed as a signal. |
| observations | id uuid PK; parcel_id uuid FK; window_start/window_end date; source text; optional composite_id; mean_ndvi numeric(6,5); valid_pixel_pct numeric(5,2); cloud_free_obs_count integer; optional rainfall_mm/temperature_anomaly_c; optional raw_object_key; feature_metadata jsonb; created_at timestamptz | FK RESTRICT; start <= end; NDVI -1..1; coverage 0..100; count >= 0; unique parcel_id/window_start/window_end/source; indexes parcel_id/window_start and source |
| assessments | id uuid PK; claim_id uuid FK; assessed_at timestamptz; score/confidence numeric(5,2); risk_band/scoring_version/config_hash/input_hash text; component_scores/rule_flags/feature_values/missing_inputs jsonb; optional model_version; optional cohort_percentile numeric(5,2); optional created_by uuid FK users | Scores 0–100; band CHECK low/medium/high/critical/insufficient_data; migration 0005 reasserts the band constraint for existing databases; scoring version and unavailable/missing component data are stored without additional database checks; immutable append-only history; indexes claim_id/assessed_at DESC and risk_band/score DESC |

| reviews | id uuid PK; claim_id/assessment_id/reviewer_id uuid FKs; decision text; optional notes; created_at timestamptz | decision CHECK clear/request_evidence/field_visit_required; database trigger rejects UPDATE/DELETE; indexes claim_id/created_at DESC, reviewer_id |
| audit_events | id uuid PK; optional actor_id uuid FK; event_type/entity_type text; optional entity_id uuid; occurred_at timestamptz; optional request_id; details jsonb | Database triggers reject UPDATE and DELETE; indexes entity/entity_id/time DESC, actor/time DESC, event_type/time DESC |
| job_runs | id uuid PK; job_type/status/idempotency_key text; attempt/max_attempts integer; optional start/finish timestamps and error text; input_ref/output_ref jsonb; timestamps | status CHECK queued/running/succeeded/failed/cancelled; valid attempts; unique job_type/idempotency_key; indexes status/created and job_type/created DESC |

The current scorer writes version `2024-25.2`. Unavailable component data is stored in the assessment JSONB fields and the `insufficient_data` band is valid in the database constraint.

Compose runs `alembic upgrade head` in a one-shot migration service after PostgreSQL is healthy, and waits for it before starting the API and workers. The PostGIS assessment band integration test also checks that `insufficient_data` can be inserted.


## Integrity and lifecycle
Retain domain history; avoid cascading deletes. Each assessment stores exact features, units, null/missing state, observation IDs, scoring/model versions and canonical input hash. Replay with the stored feature snapshot and scoring version must reproduce output. New inputs create new immutable assessments. The routine DB role cannot update/delete audit rows. Import validates geometry, SRID, validity and area and reports overlaps. Boundary source, CRS, repair policy, date nullability and policy-ref semantics remain open pending sample data.
