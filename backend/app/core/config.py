from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg://fieldproof:fieldproof-local-only@localhost:5432/fieldproof"
    jwt_secret: str = "development-only-change-me"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = Field(default=60, ge=5, le=1440)
    demo_admin_email: str = "admin@example.test"
    demo_admin_password: str = Field(default="change-me", min_length=8)
    redis_url: str = "redis://localhost:6379/0"
    minio_endpoint: str = "localhost:9000"
    minio_access_key: str = "fieldproof"
    minio_secret_key: str = "fieldproof-local-only"
    minio_bucket: str = "fieldproof-evidence"
    minio_secure: bool = False
    minio_region: str | None = None
    gee_project: str | None = None
    gee_cloud_percentage: int = 80
    gee_scale_m: int = 10
    gee_crs: str = "EPSG:4326"
    cors_origins: str = ""
    celery_task_always_eager: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
