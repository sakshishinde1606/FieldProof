from __future__ import annotations

import hashlib
import io
import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Protocol

from minio import Minio
from minio.error import S3Error
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import Observation


class CacheMiss(LookupError):
    """Raised when a replay response is not present in the raw cache."""


class RawResponseCache(Protocol):
    def get_json(self, object_key: str) -> dict[str, Any]: ...

    def put_json(self, object_key: str, payload: dict[str, Any]) -> None: ...


class MinioRawResponseCache:
    """Small JSON object cache for raw GEE adapter responses."""

    def __init__(self, client: Minio, bucket: str) -> None:
        self.client = client
        self.bucket = bucket

    @classmethod
    def from_settings(cls, settings: Settings) -> MinioRawResponseCache:
        client = Minio(
            settings.minio_endpoint,
            access_key=settings.minio_access_key,
            secret_key=settings.minio_secret_key,
            secure=settings.minio_secure,
        )
        return cls(client, settings.minio_bucket)

    def get_json(self, object_key: str) -> dict[str, Any]:
        try:
            response = self.client.get_object(self.bucket, object_key)
        except S3Error as exc:
            if exc.code in {"NoSuchKey", "NoSuchObject", "NoSuchBucket"}:
                raise CacheMiss(object_key) from exc
            raise
        try:
            return json.loads(response.read().decode("utf-8"))
        finally:
            response.close()
            response.release_conn()

    def put_json(self, object_key: str, payload: dict[str, Any]) -> None:
        if not self.client.bucket_exists(self.bucket):
            self.client.make_bucket(self.bucket)
        body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        self.client.put_object(
            self.bucket,
            object_key,
            io.BytesIO(body),
            length=len(body),
            content_type="application/json",
        )


@dataclass(frozen=True)
class ObservationPayload:
    window_start: date
    window_end: date
    source: str
    composite_id: str | None
    mean_ndvi: float | None
    valid_pixel_pct: float | None
    cloud_free_obs_count: int
    rainfall_mm: float | None
    temperature_anomaly_c: float | None
    feature_metadata: dict[str, Any]


@dataclass(frozen=True)
class AdapterResult:
    parcel_ref: str
    source: str
    observations: tuple[ObservationPayload, ...]
    raw_object_key: str
    cache_hit: bool


def _optional_float(value: Any, field: str, lower: float, upper: float | None = None) -> float | None:
    if value is None:
        return None
    result = float(value)
    if result < lower or (upper is not None and result > upper):
        raise ValueError(f"{field} must be between {lower} and {upper}")
    return result


def _parse_observation(raw: dict[str, Any], default_source: str) -> ObservationPayload:
    window_start = date.fromisoformat(str(raw["window_start"]))
    window_end = date.fromisoformat(str(raw["window_end"]))
    if window_start > window_end:
        raise ValueError("window_start must be on or before window_end")
    source = str(raw.get("source") or default_source)
    if not source or len(source) > 40:
        raise ValueError("source must be between 1 and 40 characters")
    cloud_free_obs_count = int(raw.get("cloud_free_obs_count", 0))
    if cloud_free_obs_count < 0:
        raise ValueError("cloud_free_obs_count must be non-negative")
    return ObservationPayload(
        window_start=window_start,
        window_end=window_end,
        source=source,
        composite_id=str(raw["composite_id"]) if raw.get("composite_id") is not None else None,
        mean_ndvi=_optional_float(raw.get("mean_ndvi"), "mean_ndvi", -1, 1),
        valid_pixel_pct=_optional_float(raw.get("valid_pixel_pct"), "valid_pixel_pct", 0, 100),
        cloud_free_obs_count=cloud_free_obs_count,
        rainfall_mm=_optional_float(raw.get("rainfall_mm"), "rainfall_mm", 0),
        temperature_anomaly_c=(
            float(raw["temperature_anomaly_c"]) if raw.get("temperature_anomaly_c") is not None else None
        ),
        feature_metadata=dict(raw.get("feature_metadata") or {}),
    )


def _safe_component(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", value)


class FixtureReplayAdapter:
    """Read deterministic fixture data and replay cached raw responses."""

    def __init__(self, fixture_path: Path, cache: RawResponseCache, source: str = "sentinel2_fixture") -> None:
        self.fixture_path = fixture_path
        self.cache = cache
        self.source = source

    def _object_key(self, parcel_ref: str, start: date | None, end: date | None) -> str:
        start_label = start.isoformat() if start else "all"
        end_label = end.isoformat() if end else "all"
        return f"gee/raw/{_safe_component(self.source)}/{_safe_component(parcel_ref)}/{start_label}_{end_label}.json"

    def _load_fixture(self, parcel_ref: str, start: date | None, end: date | None) -> dict[str, Any]:
        fixture_bytes = self.fixture_path.read_bytes()
        payload = json.loads(fixture_bytes.decode("utf-8"))
        if payload.get("parcel_ref") != parcel_ref:
            raise ValueError(f"Fixture parcel_ref does not match {parcel_ref}")
        observations = payload.get("observations")
        if not isinstance(observations, list) or not observations:
            raise ValueError("Fixture must contain a non-empty observations list")
        selected: list[dict[str, Any]] = []
        for raw in observations:
            parsed = _parse_observation(raw, str(payload.get("source") or self.source))
            if start and parsed.window_end < start:
                continue
            if end and parsed.window_start > end:
                continue
            selected.append(raw)
        if not selected:
            raise ValueError("Fixture has no observations in the requested date range")
        return {
            "schema_version": int(payload.get("schema_version", 1)),
            "parcel_ref": parcel_ref,
            "source": str(payload.get("source") or self.source),
            "observations": selected,
            "fixture_sha256": hashlib.sha256(fixture_bytes).hexdigest(),
        }

    def fetch(
        self,
        parcel_ref: str,
        *,
        start: date | None = None,
        end: date | None = None,
        mode: str = "fixture",
    ) -> AdapterResult:
        if mode not in {"fixture", "replay"}:
            raise ValueError("mode must be fixture or replay")
        if start and end and start > end:
            raise ValueError("start must be on or before end")
        object_key = self._object_key(parcel_ref, start, end)
        try:
            payload = self.cache.get_json(object_key)
            cache_hit = True
        except CacheMiss:
            if mode == "replay":
                raise
            payload = self._load_fixture(parcel_ref, start, end)
            self.cache.put_json(object_key, payload)
            cache_hit = False
        observations = tuple(
            _parse_observation(raw, str(payload.get("source") or self.source)) for raw in payload["observations"]
        )
        return AdapterResult(
            parcel_ref=parcel_ref,
            source=str(payload.get("source") or self.source),
            observations=observations,
            raw_object_key=object_key,
            cache_hit=cache_hit,
        )


def upsert_observations(db: Session, parcel_id: Any, result: AdapterResult) -> int:
    """Upsert one parcel batch by the schema's parcel/window/source identity."""
    unique: dict[tuple[date, date, str], ObservationPayload] = {}
    for observation in result.observations:
        unique[(observation.window_start, observation.window_end, observation.source)] = observation
    if not unique:
        return 0
    rows = [
        {
            "parcel_id": parcel_id,
            "window_start": observation.window_start,
            "window_end": observation.window_end,
            "source": observation.source,
            "composite_id": observation.composite_id,
            "mean_ndvi": observation.mean_ndvi,
            "valid_pixel_pct": observation.valid_pixel_pct,
            "cloud_free_obs_count": observation.cloud_free_obs_count,
            "rainfall_mm": observation.rainfall_mm,
            "temperature_anomaly_c": observation.temperature_anomaly_c,
            "raw_object_key": result.raw_object_key,
            "feature_metadata": observation.feature_metadata,
        }
        for observation in unique.values()
    ]
    statement = pg_insert(Observation).values(rows)
    statement = statement.on_conflict_do_update(
        index_elements=["parcel_id", "window_start", "window_end", "source"],
        set_={
            "composite_id": statement.excluded.composite_id,
            "mean_ndvi": statement.excluded.mean_ndvi,
            "valid_pixel_pct": statement.excluded.valid_pixel_pct,
            "cloud_free_obs_count": statement.excluded.cloud_free_obs_count,
            "rainfall_mm": statement.excluded.rainfall_mm,
            "temperature_anomaly_c": statement.excluded.temperature_anomaly_c,
            "raw_object_key": statement.excluded.raw_object_key,
            "feature_metadata": statement.excluded.feature_metadata,
        },
    )
    db.execute(statement)
    return len(rows)
