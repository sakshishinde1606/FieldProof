from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from minio import Minio
from redis import Redis
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.auth import router as auth_router
from app.api.benchmarks import router as benchmarks_router
from app.api.claims import router as claims_router
from app.api.jobs import router as jobs_router
from app.core.config import get_settings
from app.db.session import engine

app = FastAPI(title="FieldProof API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in get_settings().cors_origins.split(",") if origin.strip()],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(auth_router, prefix="/api/v1")
app.include_router(benchmarks_router, prefix="/api/v1")
app.include_router(claims_router, prefix="/api/v1")
app.include_router(jobs_router, prefix="/api/v1")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


def _readiness_database() -> None:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))


def _readiness_redis() -> None:
    settings = get_settings()
    client = Redis.from_url(settings.redis_url, socket_connect_timeout=2, socket_timeout=2)
    try:
        client.ping()
    finally:
        client.close()


def _readiness_minio() -> None:
    settings = get_settings()
    client = Minio(
        settings.minio_endpoint,
        access_key=settings.minio_access_key,
        secret_key=settings.minio_secret_key,
        secure=settings.minio_secure,
        region=settings.minio_region,
    )
    if not client.bucket_exists(settings.minio_bucket):
        raise RuntimeError(f"bucket {settings.minio_bucket!r} does not exist")


@app.get("/ready")
def ready() -> dict[str, object]:
    checks = {"database": _readiness_database, "redis": _readiness_redis, "minio": _readiness_minio}
    components: dict[str, str] = {}
    for name, check in checks.items():
        try:
            check()
        except (SQLAlchemyError, OSError, RuntimeError, ValueError) as exc:
            components[name] = f"{type(exc).__name__}: {exc}"
        else:
            components[name] = "ok"
    failed = {name: detail for name, detail in components.items() if detail != "ok"}
    if failed:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "not_ready", "components": components, "errors": failed},
        )
    return {"status": "ready", "components": components}
