# Oracle Always Free deployment

Oracle's current Always Free Ampere allowance is 2 OCPUs and 12 GB RAM in total (the older 4 OCPU / 24 GB allowance is no longer the free-tier shape). FieldProof alone needs about 3-4 GB RAM, while Claim Verifier needs about 6-8 GB during CPU inference. Running both stacks on one current free VM leaves too little memory headroom.

For a zero-cost two-site deployment, keep Claim Verifier on the Oracle VM and deploy FieldProof with the Render Blueprint described in [docs/RENDER.md](../../docs/RENDER.md). This Oracle overlay remains suitable when FieldProof runs alone on an Oracle VM or when additional capacity is available.

Use an Ubuntu 24.04 (ARM64) Ampere A1 VM when running FieldProof here.

## Configure

From the repository root on the VM:

```bash
cp deploy/oracle/env.production.example .env
```

Edit `.env` and replace all passwords and the JWT secret. Use the same database password in `POSTGRES_PASSWORD` and `DATABASE_URL`. For an IP-only link, keep `FIELD_BIND=0.0.0.0` and open TCP port 18001 in the Oracle security list. For HTTPS with a domain, set `FIELD_BIND=127.0.0.1`, point DNS at the VM, and proxy `127.0.0.1:18001` with Caddy; see `Caddyfile.example`.

## Start

```bash
docker compose -p fieldproof \
  -f docker-compose.yml \
  -f deploy/oracle/docker-compose.yml \
  up -d --build
```

The existing migration and MinIO initialization services must finish before the API and workers become ready. Then create the synthetic demo records:

```bash
docker compose -p fieldproof \
  -f docker-compose.yml \
  -f deploy/oracle/docker-compose.yml \
  exec api python -m app.cli seed-demo

docker compose -p fieldproof \
  -f docker-compose.yml \
  -f deploy/oracle/docker-compose.yml \
  exec api python -m app.cli ingest-all-synthetic-observations
```

Check the stack:

```bash
docker compose -p fieldproof \
  -f docker-compose.yml \
  -f deploy/oracle/docker-compose.yml \
  ps
curl http://127.0.0.1:18081/ready
```

Open `http://ORACLE_IP:18001` for the IP-only deployment, or `https://fieldproof.example.com` when Caddy and DNS are configured. Sign in with the `DEMO_ADMIN_EMAIL` and `DEMO_ADMIN_PASSWORD` values from `.env`. The demo remains synthetic and uses recorded fixture observations; no live Earth Engine credentials are required.

## Static frontend on Cloudflare Pages

For the separate static frontend and Oracle API setup, follow [CLOUDFLARE_PAGES.md](CLOUDFLARE_PAGES.md). It covers Pages build settings, API HTTPS, and the CORS_ORIGINS value. The Pages frontend is public; keep Oracle services protected and use synthetic demo data.

