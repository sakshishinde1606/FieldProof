from app.core.config import Settings
from app.services.observation_ingestion import MinioRawResponseCache


def test_celery_eager_mode_is_opt_in(monkeypatch):
    monkeypatch.delenv("CELERY_TASK_ALWAYS_EAGER", raising=False)

    assert Settings(_env_file=None).celery_task_always_eager is False


def test_celery_eager_mode_reads_environment(monkeypatch):
    monkeypatch.setenv("CELERY_TASK_ALWAYS_EAGER", "true")

    assert Settings(_env_file=None).celery_task_always_eager is True


def test_minio_region_is_optional_and_reads_environment(monkeypatch):
    monkeypatch.delenv("MINIO_REGION", raising=False)
    assert Settings(_env_file=None).minio_region is None

    monkeypatch.setenv("MINIO_REGION", "auto")
    assert Settings(_env_file=None).minio_region == "auto"


def test_minio_cache_client_uses_configured_region(monkeypatch):
    captured: dict[str, object] = {}

    def fake_minio(endpoint: str, **kwargs: object) -> object:
        captured["endpoint"] = endpoint
        captured["region"] = kwargs.get("region")
        return object()

    monkeypatch.setattr("app.services.observation_ingestion.Minio", fake_minio)
    settings = Settings(_env_file=None, minio_region="auto")

    MinioRawResponseCache.from_settings(settings)

    assert captured == {"endpoint": settings.minio_endpoint, "region": "auto"}
