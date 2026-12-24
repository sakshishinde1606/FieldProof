# Zero-cost hybrid deployment

Recommended split for the current free tiers:

- **Claim Verifier:** Oracle Cloud Always Free Ampere VM (2 OCPU, 12 GB RAM).
- **FieldProof:** Render Blueprint (`render.yaml`), Supabase PostgreSQL with PostGIS, Upstash Redis, and Cloudflare R2.

Oracle's Always Free Ampere allowance is now 2 OCPU / 12 GB in total, not the older 4 OCPU / 24 GB. Claim Verifier needs roughly 6-8 GB during CPU inference and should remain the Oracle VM's only demo stack. FieldProof would push the combined memory use to the VM's limit and compete for the two CPU cores.

This Render path is for FieldProof only. It is not a replacement for Claim Verifier's local models, Qdrant, Redis, PostgreSQL, and CPU-heavy workers.

## 1. Provision the managed services

1. **Supabase:** Create a project near Singapore. Enable `postgis` and `citext` if the migration role cannot create them directly. Copy the **session pooler** connection string (not the direct IPv6-only host), change its scheme to `postgresql+psycopg://`, and keep `sslmode=require`.
2. **Upstash Redis:** Create a regional Redis database and copy its TLS URL (`rediss://...`).
3. **Cloudflare R2:** Create the `fieldproof-evidence` bucket. Create an S3 API token with Object Read & Write access, then note the endpoint in the form `<account-id>.r2.cloudflarestorage.com`. The Blueprint sets `MINIO_REGION=auto` so the MinIO client signs requests for R2 instead of calling the unsupported `GetBucketLocation` API.

The 512 MB PostgreSQL database and Redis free quotas are sufficient for the synthetic demo, but the Supabase project can pause after inactivity and all services have free-tier bandwidth/request limits.

## 2. Create the Render Blueprint

Push this repository to GitHub, then create a Render Blueprint from `render.yaml`. Supply these `sync: false` values for `fieldproof-api`:

| Variable | Value |
|---|---|
| `DATABASE_URL` | Supabase session-pooler URL with `postgresql+psycopg://` |
| `REDIS_URL` | Upstash TLS URL |
| `CORS_ORIGINS` | The final frontend origin, for example `https://fieldproof-web.onrender.com` |
| `MINIO_ENDPOINT` | `<account-id>.r2.cloudflarestorage.com` |
| `MINIO_ACCESS_KEY` | R2 access key ID |
| `MINIO_SECRET_KEY` | R2 secret access key |
| `DEMO_ADMIN_PASSWORD` | A dedicated demo password |

For `fieldproof-web`, set `VITE_API_BASE_URL` to the API URL with the version prefix, for example `https://fieldproof-api.onrender.com/api/v1`. The frontend normalizes the URL, so the bare API origin (`https://fieldproof-api.onrender.com`) also works. If Render assigns a different service hostname, update both `VITE_API_BASE_URL` and the API's `CORS_ORIGINS` and redeploy.

The API starts with `backend/render-start.sh`, which applies Alembic migrations and then starts Uvicorn on Render's `PORT`. Render's free API instance sleeps after inactivity, so the first request after a quiet period will be slow.

## 3. Seed once

Set `SEED_DEMO_ON_START=true` on `fieldproof-api` and redeploy. After the service becomes healthy, confirm that the demo records and observations exist, then set it back to `false` so later cold starts do not reseed.

## Deployment behavior and limits

- `CELERY_TASK_ALWAYS_EAGER=true` executes assessment jobs inside the API request. It is opt-in and defaults to `false` for Docker Compose and tests.
- FieldProof has no periodic Celery Beat schedule, so the proposed GitHub Actions scheduler is unnecessary for the current feature set.
- The existing backend image installs Cairo, Pango, and GDK-Pixbuf, so PDF export uses the same WeasyPrint setup as Compose.
- Fixture/replay GEE mode remains the default. Do not configure live Earth Engine calls for this demo deployment.
- Render's free web instance has very limited CPU/RAM and no persistent local disk. Large PDFs or concurrent requests can be slow; stored evidence lives in Supabase and R2 instead.
- Oracle's Always Free compute can be reclaimed when idle under its published policy, while Render free web services sleep after 15 minutes. Neither option is a production SLA.
