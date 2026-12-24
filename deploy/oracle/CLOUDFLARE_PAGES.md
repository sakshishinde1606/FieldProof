# Cloudflare Pages frontend

FieldProof can serve its Vite frontend from Cloudflare Pages while the API and its stateful services run on the Oracle VM. Pages keeps the static dashboard available independently; API-backed workflows require the Oracle VM to be running.

## Pages project settings

Create a Pages project from the FieldProof Git repository with:

- Root directory: `frontend`
- Build command: `npm run build`
- Build output directory: `dist`
- Environment variable: `VITE_API_BASE_URL=https://api.fieldproof.example.com/api/v1`

Replace the API URL with the public HTTPS origin configured for the Oracle API. Add a `frontend/public/_redirects` file containing `/* /index.html 200` so client-side routes work when refreshed. Add the final Pages URL to `CORS_ORIGINS` on Oracle (comma-separated origins, no path), then recreate the API container so FastAPI reads it.

## Oracle API

Give the Oracle API a stable HTTPS hostname such as `api.fieldproof.example.com`, reverse proxied to the API container on port 18081. The existing web/nginx service is optional when Cloudflare Pages serves the frontend. Keep the API, database, Redis, and MinIO ports private; only expose HTTPS through the proxy. Set `CORS_ORIGINS` to the exact Pages origin, for example `https://fieldproof.pages.dev` (and add a custom frontend domain as a second comma-separated origin if used).

On the Oracle host, update `.env` and restart the API:

```bash
docker compose -p fieldproof -f docker-compose.yml -f deploy/oracle/docker-compose.yml up -d --build api
```

Check the external API health endpoint at `https://api.fieldproof.example.com/health`, then open the Pages URL and sign in with the seeded admin account. Seed demo data on Oracle using the commands in [the Oracle deployment guide](README.md).

## Limitation

Cloudflare Pages hosts only the frontend. The free static hosting does not keep the Oracle API alive; availability of login, claim data, and other API actions depends on the Oracle VM and its network configuration. Use synthetic demo data and a dedicated demo password for a public portfolio instance.
