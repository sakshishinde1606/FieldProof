from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg://fieldproof:fieldproof-local-only@localhost:5432/fieldproof"
    jwt_secret: str = "development-only-change-me"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60
    demo_admin_email: str = "admin@example.test"
    demo_admin_password: str = "change-me"
    redis_url: str = "redis://localhost:6379/0"
    minio_endpoint: str = "localhost:9000"
    minio_access_key: str = "fieldproof"
    minio_secret_key: str = "fieldproof-local-only"
    minio_bucket: str = "fieldproof-evidence"
    minio_secure: bool = False
    gee_project: str | None = None
    gee_cloud_percentage: int = 80
    gee_scale_m: int = 10
    gee_crs: str = "EPSG:4326"


@lru_cache
def get_settings() -> Settings:
    return Settings()
