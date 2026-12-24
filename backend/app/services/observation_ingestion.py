from __future__ import annotations

import hashlib
import io
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

from minio import Minio
from minio.error import S3Error
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import JobRun, Observation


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
            region=settings.minio_region,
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
    coverage_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class BatchParcelInput:
    parcel_id: Any
    parcel_ref: str
    geometry: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class BatchParcelResult:
    parcel_ref: str
    observations: tuple[ObservationPayload, ...]
    coverage_metadata: dict[str, Any]
    error: str | None = None


@dataclass(frozen=True)
class BatchAdapterResult:
    source: str
    parcel_results: tuple[BatchParcelResult, ...]
    raw_object_key: str
    cache_hit: bool
    coverage_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class BatchIngestionResult:
    job_type: str
    idempotency_key: str
    status: str
    raw_object_key: str | None
    observations_upserted: int
    failed_parcels: tuple[dict[str, str], ...]
    cache_hit: bool
    idempotent_replay: bool = False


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
    """Read fixture data, replay cached responses, or fetch Sentinel-2 from GEE."""

    gee_collection_id = "COPERNICUS/S2_SR_HARMONIZED"
    live_source = "sentinel2_gee"
    _masked_scl_classes = (3, 8, 9, 10, 11)

    def __init__(
        self,
        fixture_path: Path,
        cache: RawResponseCache,
        source: str = "sentinel2_fixture",
        *,
        gee_api: Any | None = None,
        gee_project: str | None = None,
        cloud_percentage: int = 80,
        scale_m: int = 10,
        crs: str = "EPSG:4326",
        max_pixels: int = 1_000_000_000,
    ) -> None:
        self.fixture_path = fixture_path
        self.cache = cache
        self.source = source
        self.gee_api = gee_api
        self.gee_project = gee_project
        if not 0 <= cloud_percentage <= 100:
            raise ValueError("cloud_percentage must be between 0 and 100")
        if scale_m <= 0:
            raise ValueError("scale_m must be positive")
        if not crs:
            raise ValueError("crs must be non-empty")
        if max_pixels <= 0:
            raise ValueError("max_pixels must be positive")
        self.cloud_percentage = cloud_percentage
        self.scale_m = scale_m
        self.crs = crs
        self.max_pixels = max_pixels
        self._gee_initialized = False

    def _object_key(self, parcel_ref: str, start: date | None, end: date | None, *, source: str | None = None) -> str:
        start_label = start.isoformat() if start else "all"
        end_label = end.isoformat() if end else "all"
        source_label = source or self.source
        return f"gee/raw/{_safe_component(source_label)}/{_safe_component(parcel_ref)}/{start_label}_{end_label}.json"

    def _load_fixture(self, parcel_ref: str, start: date | None, end: date | None) -> dict[str, Any]:
        fixture_bytes = self.fixture_path.read_bytes()
        payload = json.loads(fixture_bytes.decode("utf-8"))
        parcel_payload = payload
        if isinstance(payload.get("parcel_profiles"), dict):
            profile_name = payload["parcel_profiles"].get(parcel_ref)
            profiles = payload.get("profiles") or {}
            parcel_payload = profiles.get(profile_name) if isinstance(profiles, dict) else None
            if not isinstance(parcel_payload, dict):
                raise TypeError(f"Fixture has no profile for parcel {parcel_ref}")
        elif isinstance(payload.get("parcels"), dict):
            parcel_payload = payload["parcels"].get(parcel_ref)
            if not isinstance(parcel_payload, dict):
                raise TypeError(f"Fixture has no parcel {parcel_ref}")
        elif payload.get("parcel_ref") != parcel_ref:
            raise ValueError(f"Fixture parcel_ref does not match {parcel_ref}")
        observations = parcel_payload.get("observations")
        if not isinstance(observations, list) or not observations:
            raise ValueError("Fixture must contain a non-empty observations list")
        source = str(parcel_payload.get("source") or payload.get("source") or self.source)
        selected: list[dict[str, Any]] = []
        for raw in observations:
            parsed = _parse_observation(raw, source)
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
            "source": source,
            "observations": selected,
            "fixture_sha256": hashlib.sha256(fixture_bytes).hexdigest(),
        }

    def batch_idempotency_key(
        self,
        parcels: Sequence[BatchParcelInput],
        *,
        start: date,
        end: date,
        mode: str,
    ) -> str:
        source = self.live_source if mode == "live" else self.source
        refs = ",".join(sorted(parcel.parcel_ref for parcel in parcels))
        material = "|".join(
            (
                source,
                refs,
                start.isoformat(),
                end.isoformat(),
                str(self.cloud_percentage),
                str(self.scale_m),
                self.crs,
            )
        )
        return hashlib.sha256(material.encode()).hexdigest()

    def _batch_object_key(
        self, parcels: Sequence[BatchParcelInput], *, start: date, end: date, mode: str
    ) -> tuple[str, str]:
        source = self.live_source if mode == "live" else self.source
        key = self.batch_idempotency_key(parcels, start=start, end=end, mode=mode)
        return f"gee/raw/{_safe_component(source)}/batch/{key}.json", key

    def _load_fixture_batch(self, parcels: Sequence[BatchParcelInput], *, start: date, end: date) -> dict[str, Any]:
        entries: list[dict[str, Any]] = []
        source = self.source
        for parcel in parcels:
            try:
                payload = self._load_fixture(parcel.parcel_ref, start, end)
            except Exception as exc:  # noqa: BLE001 - a bad parcel must be isolated from the batch
                entries.append({"parcel_ref": parcel.parcel_ref, "observations": [], "error": str(exc)})
                continue
            source = str(payload.get("source") or source)
            entries.append(
                {
                    "parcel_ref": parcel.parcel_ref,
                    "observations": payload["observations"],
                    "coverage_metadata": dict(payload.get("coverage_metadata") or {}),
                }
            )
        return {
            "schema_version": 2,
            "source": source,
            "parcels": entries,
            "coverage_metadata": {"mode": "fixture", "parcel_count": len(parcels)},
        }

    def _load_gee(self) -> Any:
        if self.gee_api is None:
            try:
                import ee
            except ImportError as exc:  # pragma: no cover - dependency is declared, but keep the error useful
                raise RuntimeError("earthengine-api is required for live mode") from exc
            self.gee_api = ee
        if not self._gee_initialized:
            initialize = getattr(self.gee_api, "Initialize", None)
            if initialize is not None:
                if self.gee_project:
                    initialize(project=self.gee_project)
                else:
                    initialize()
            self._gee_initialized = True
        return self.gee_api

    @staticmethod
    def _get_info(value: Any) -> Any:
        return value.getInfo() if hasattr(value, "getInfo") else value

    @staticmethod
    def _geojson_geometry(parcel_geometry: Mapping[str, Any]) -> Mapping[str, Any]:
        geometry = parcel_geometry.get("geometry") if parcel_geometry.get("type") == "Feature" else parcel_geometry
        if not isinstance(geometry, Mapping) or geometry.get("type") not in {"Polygon", "MultiPolygon"}:
            raise ValueError("parcel_geometry must be a GeoJSON Polygon, MultiPolygon, or Feature")
        return geometry

    def _cloud_mask(self, image: Any) -> Any:
        scl = image.select("SCL")
        clear = scl.neq(self._masked_scl_classes[0])
        for class_value in self._masked_scl_classes[1:]:
            clear = clear.And(scl.neq(class_value))
        ndvi = image.normalizedDifference(["B8", "B4"]).rename("NDVI")
        return ndvi.updateMask(clear).copyProperties(image, ["system:time_start", "system:index"])

    def _load_live(
        self,
        parcel_ref: str,
        *,
        start: date,
        end: date,
        parcel_geometry: Mapping[str, Any] | None,
    ) -> dict[str, Any]:
        if parcel_geometry is None:
            raise ValueError("parcel_geometry is required for live mode")
        ee = self._load_gee()
        geometry = self._geojson_geometry(parcel_geometry)
        parcel = ee.Geometry(geometry)
        collection = (
            ee.ImageCollection(self.gee_collection_id)
            .filterBounds(parcel)
            .filterDate(start.isoformat(), (end + timedelta(days=1)).isoformat())
            .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", self.cloud_percentage))
        )
        image_count = int(self._get_info(collection.size()) or 0)
        metadata: dict[str, Any] = {
            "collection": self.gee_collection_id,
            "cloud_percentage_threshold": self.cloud_percentage,
            "date_start": start.isoformat(),
            "date_end": end.isoformat(),
            "image_count": image_count,
            "scale_m": self.scale_m,
        }
        if image_count == 0:
            metadata.update({"empty_window": True, "valid_pixel_pct": 0.0})
            return {
                "schema_version": 2,
                "parcel_ref": parcel_ref,
                "source": self.live_source,
                "coverage_metadata": metadata,
                "observations": [
                    {
                        "window_start": start.isoformat(),
                        "window_end": end.isoformat(),
                        "composite_id": None,
                        "mean_ndvi": None,
                        "valid_pixel_pct": 0.0,
                        "cloud_free_obs_count": 0,
                        "feature_metadata": metadata,
                    }
                ],
            }

        composite = collection.map(self._cloud_mask).median()
        reducer = ee.Reducer.mean()
        ndvi_stats = (
            self._get_info(
                composite.reduceRegion(reducer=reducer, geometry=parcel, scale=self.scale_m, maxPixels=self.max_pixels)
            )
            or {}
        )
        valid_mask = composite.mask().rename("valid_pixel_fraction")
        coverage_stats = (
            self._get_info(
                valid_mask.reduceRegion(reducer=reducer, geometry=parcel, scale=self.scale_m, maxPixels=self.max_pixels)
            )
            or {}
        )
        mean_ndvi = ndvi_stats.get("NDVI")
        valid_fraction = coverage_stats.get("valid_pixel_fraction")
        valid_pixel_pct = None if valid_fraction is None else round(float(valid_fraction) * 100, 2)
        if valid_pixel_pct is not None:
            valid_pixel_pct = max(0.0, min(100.0, valid_pixel_pct))
        metadata.update(
            {
                "empty_window": False,
                "valid_pixel_pct": valid_pixel_pct,
            }
        )
        composite_id = hashlib.sha256(
            f"{self.gee_collection_id}:{parcel_ref}:{start.isoformat()}:{end.isoformat()}".encode()
        ).hexdigest()[:24]
        return {
            "schema_version": 2,
            "parcel_ref": parcel_ref,
            "source": self.live_source,
            "coverage_metadata": metadata,
            "observations": [
                {
                    "window_start": start.isoformat(),
                    "window_end": end.isoformat(),
                    "composite_id": composite_id,
                    "mean_ndvi": mean_ndvi,
                    "valid_pixel_pct": valid_pixel_pct,
                    "cloud_free_obs_count": image_count,
                    "feature_metadata": metadata,
                }
            ],
        }

    def _load_live_batch(
        self,
        parcels: Sequence[BatchParcelInput],
        *,
        start: date,
        end: date,
        max_attempts: int,
        batch_key: str,
    ) -> dict[str, Any]:
        ee = self._load_gee()
        valid_parcels: list[tuple[BatchParcelInput, Any]] = []
        entries: dict[str, dict[str, Any]] = {}
        for parcel in parcels:
            try:
                if parcel.geometry is None:
                    raise ValueError("parcel geometry is required for live mode")
                geometry = self._geojson_geometry(parcel.geometry)
                valid_parcels.append((parcel, ee.Geometry(geometry)))
            except Exception as exc:  # noqa: BLE001 - a bad geometry must be isolated from the batch
                entries[parcel.parcel_ref] = {
                    "parcel_ref": parcel.parcel_ref,
                    "observations": [],
                    "error": str(exc),
                }
        if not valid_parcels:
            return {
                "schema_version": 2,
                "source": self.live_source,
                "parcels": list(entries.values()),
                "coverage_metadata": {"mode": "live", "parcel_count": len(parcels), "batch_idempotency_key": batch_key},
            }

        feature_list = [ee.Feature(geometry, {"parcel_ref": parcel.parcel_ref}) for parcel, geometry in valid_parcels]
        feature_collection = ee.FeatureCollection(feature_list)
        region = feature_collection.geometry()
        collection = (
            ee.ImageCollection(self.gee_collection_id)
            .filterBounds(region)
            .filterDate(start.isoformat(), (end + timedelta(days=1)).isoformat())
            .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", self.cloud_percentage))
        )
        image_count = int(self._get_info(collection.size()) or 0)
        metadata: dict[str, Any] = {
            "collection": self.gee_collection_id,
            "cloud_percentage_threshold": self.cloud_percentage,
            "date_start": start.isoformat(),
            "date_end": end.isoformat(),
            "image_count": image_count,
            "scale_m": self.scale_m,
            "crs": self.crs,
            "batch_idempotency_key": batch_key,
        }
        if image_count == 0:
            for parcel, _ in valid_parcels:
                entries[parcel.parcel_ref] = {
                    "parcel_ref": parcel.parcel_ref,
                    "coverage_metadata": {**metadata, "empty_window": True, "valid_pixel_pct": 0.0},
                    "observations": [
                        {
                            "window_start": start.isoformat(),
                            "window_end": end.isoformat(),
                            "composite_id": None,
                            "mean_ndvi": None,
                            "valid_pixel_pct": 0.0,
                            "cloud_free_obs_count": 0,
                            "feature_metadata": {**metadata, "empty_window": True, "valid_pixel_pct": 0.0},
                        }
                    ],
                }
            return {
                "schema_version": 2,
                "source": self.live_source,
                "parcels": list(entries.values()),
                "coverage_metadata": metadata,
            }

        last_error: Exception | None = None
        reduced_info: dict[str, Any] | None = None
        for attempt in range(1, max_attempts + 1):
            try:
                composite = collection.map(self._cloud_mask).median()
                valid_mask = composite.mask().rename("valid_pixel_fraction")
                reduced_info = (
                    self._get_info(
                        composite.addBands(valid_mask).reduceRegions(
                            collection=feature_collection,
                            reducer=ee.Reducer.mean(),
                            scale=self.scale_m,
                            crs=self.crs,
                            maxPixelsPerRegion=self.max_pixels,
                        )
                    )
                    or {}
                )
                metadata["attempt_count"] = attempt
                break
            except Exception as exc:  # noqa: BLE001 - retry transient Earth Engine failures
                last_error = exc
                if attempt == max_attempts:
                    metadata["attempt_count"] = attempt
        if reduced_info is None:
            for parcel, _ in valid_parcels:
                entries[parcel.parcel_ref] = {
                    "parcel_ref": parcel.parcel_ref,
                    "observations": [],
                    "error": f"reduceRegions failed after {max_attempts} attempts: {last_error}",
                }
            return {
                "schema_version": 2,
                "source": self.live_source,
                "parcels": list(entries.values()),
                "coverage_metadata": metadata,
            }

        properties_by_ref: dict[str, dict[str, Any]] = {}
        for feature in reduced_info.get("features", []):
            properties = dict(feature.get("properties") or {})
            parcel_ref = properties.get("parcel_ref")
            if parcel_ref:
                properties_by_ref[str(parcel_ref)] = properties
        for parcel, _ in valid_parcels:
            properties = properties_by_ref.get(parcel.parcel_ref)
            if properties is None:
                entries[parcel.parcel_ref] = {
                    "parcel_ref": parcel.parcel_ref,
                    "observations": [],
                    "error": "reduceRegions returned no feature for parcel",
                }
                continue
            mean_ndvi = properties.get("NDVI")
            valid_fraction = properties.get("valid_pixel_fraction")
            valid_pixel_pct = None if valid_fraction is None else round(float(valid_fraction) * 100, 2)
            if valid_pixel_pct is not None:
                valid_pixel_pct = max(0.0, min(100.0, valid_pixel_pct))
            parcel_metadata = {
                **metadata,
                "empty_window": False,
                "valid_pixel_pct": valid_pixel_pct,
            }
            composite_id = hashlib.sha256(
                f"{self.gee_collection_id}:{parcel.parcel_ref}:{start.isoformat()}:{end.isoformat()}".encode()
            ).hexdigest()[:24]
            entries[parcel.parcel_ref] = {
                "parcel_ref": parcel.parcel_ref,
                "coverage_metadata": parcel_metadata,
                "observations": [
                    {
                        "window_start": start.isoformat(),
                        "window_end": end.isoformat(),
                        "composite_id": composite_id,
                        "mean_ndvi": mean_ndvi,
                        "valid_pixel_pct": valid_pixel_pct,
                        "cloud_free_obs_count": image_count,
                        "feature_metadata": parcel_metadata,
                    }
                ],
            }
        return {
            "schema_version": 2,
            "source": self.live_source,
            "parcels": list(entries.values()),
            "coverage_metadata": metadata,
        }

    @staticmethod
    def _parse_batch_payload(payload: dict[str, Any], source: str) -> tuple[BatchParcelResult, ...]:
        raw_parcels = payload.get("parcels")
        if not isinstance(raw_parcels, list):
            raise TypeError("Batch response must contain a parcels list")
        results: list[BatchParcelResult] = []
        for raw in raw_parcels:
            if not isinstance(raw, dict) or not raw.get("parcel_ref"):
                raise ValueError("Batch response parcel entries need parcel_ref")
            observations = tuple(
                _parse_observation(observation, str(payload.get("source") or source))
                for observation in raw.get("observations", [])
            )
            results.append(
                BatchParcelResult(
                    parcel_ref=str(raw["parcel_ref"]),
                    observations=observations,
                    coverage_metadata=dict(raw.get("coverage_metadata") or {}),
                    error=str(raw["error"]) if raw.get("error") else None,
                )
            )
        return tuple(results)

    def fetch_batch(
        self,
        parcels: Sequence[BatchParcelInput],
        *,
        start: date,
        end: date,
        mode: str = "fixture",
        max_attempts: int = 3,
    ) -> BatchAdapterResult:
        if not parcels:
            raise ValueError("at least one parcel is required")
        if mode not in {"fixture", "replay", "live"}:
            raise ValueError("mode must be fixture, replay, or live")
        if start > end:
            raise ValueError("start must be on or before end")
        if max_attempts <= 0:
            raise ValueError("max_attempts must be positive")
        object_key, batch_key = self._batch_object_key(parcels, start=start, end=end, mode=mode)
        try:
            payload = self.cache.get_json(object_key)
            cache_hit = True
        except CacheMiss:
            if mode == "replay":
                raise
            if mode == "live":
                payload = self._load_live_batch(
                    parcels, start=start, end=end, max_attempts=max_attempts, batch_key=batch_key
                )
            else:
                payload = self._load_fixture_batch(parcels, start=start, end=end)
            self.cache.put_json(object_key, payload)
            cache_hit = False
        source = str(payload.get("source") or (self.live_source if mode == "live" else self.source))
        parsed = self._parse_batch_payload(payload, source)
        metadata = {
            **dict(payload.get("coverage_metadata") or {}),
            "batch_idempotency_key": batch_key,
            "parcel_count": len(parcels),
            "failed_parcel_count": sum(1 for result in parsed if result.error),
        }
        return BatchAdapterResult(
            source=source,
            parcel_results=parsed,
            raw_object_key=object_key,
            cache_hit=cache_hit,
            coverage_metadata=metadata,
        )

    def fetch(
        self,
        parcel_ref: str,
        *,
        start: date | None = None,
        end: date | None = None,
        mode: str = "fixture",
        parcel_geometry: Mapping[str, Any] | None = None,
    ) -> AdapterResult:
        if mode not in {"fixture", "replay", "live"}:
            raise ValueError("mode must be fixture, replay, or live")
        if start and end and start > end:
            raise ValueError("start must be on or before end")
        if mode == "live" and (start is None or end is None):
            raise ValueError("start and end are required for live mode")
        object_key = self._object_key(parcel_ref, start, end, source=self.live_source if mode == "live" else None)
        try:
            payload = self.cache.get_json(object_key)
            cache_hit = True
        except CacheMiss:
            if mode == "replay":
                raise
            if mode == "live":
                payload = self._load_live(
                    parcel_ref,
                    start=start,
                    end=end,
                    parcel_geometry=parcel_geometry,  # type: ignore[arg-type]
                )
            else:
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
            coverage_metadata=dict(payload.get("coverage_metadata") or {}),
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


def ingest_observation_batch(
    db: Session,
    adapter: FixtureReplayAdapter,
    parcels: Sequence[BatchParcelInput],
    *,
    start: date,
    end: date,
    mode: str = "fixture",
    max_attempts: int = 3,
    job_type: str = "observation_batch",
    idempotency_key: str | None = None,
) -> BatchIngestionResult:
    if max_attempts <= 0:
        raise ValueError("max_attempts must be positive")
    parcel_inputs = tuple(parcels)
    if not parcel_inputs:
        raise ValueError("at least one parcel is required")
    batch_key = idempotency_key or adapter.batch_idempotency_key(parcel_inputs, start=start, end=end, mode=mode)
    existing = db.scalar(select(JobRun).where(JobRun.job_type == job_type, JobRun.idempotency_key == batch_key))
    if existing is not None and existing.status == "succeeded":
        output = dict(existing.output_ref or {})
        failed = tuple(dict(item) for item in output.get("failed_parcels", []))
        return BatchIngestionResult(
            job_type=job_type,
            idempotency_key=batch_key,
            status=existing.status,
            raw_object_key=output.get("raw_object_key"),
            observations_upserted=int(output.get("observations_upserted", 0)),
            failed_parcels=failed,
            cache_hit=True,
            idempotent_replay=True,
        )

    now = datetime.now(UTC)
    if existing is None:
        job = JobRun(
            job_type=job_type,
            status="queued",
            idempotency_key=batch_key,
            attempt=0,
            max_attempts=max_attempts,
            input_ref={
                "parcel_refs": [parcel.parcel_ref for parcel in parcel_inputs],
                "window_start": start.isoformat(),
                "window_end": end.isoformat(),
                "mode": mode,
            },
        )
        db.add(job)
        db.flush()
    else:
        job = existing
        job.max_attempts = max_attempts
    job.status = "running"
    job.started_at = now
    job.error_summary = None

    batch_result: BatchAdapterResult | None = None
    last_error: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        job.attempt = attempt
        try:
            batch_result = adapter.fetch_batch(
                parcel_inputs, start=start, end=end, mode=mode, max_attempts=max_attempts
            )
            break
        except Exception as exc:  # noqa: BLE001 - retry the whole job before recording parcel failures
            last_error = exc
            if attempt == max_attempts:
                failed = tuple({"parcel_ref": parcel.parcel_ref, "error": str(exc)} for parcel in parcel_inputs)
                output = {
                    "raw_object_key": None,
                    "observations_upserted": 0,
                    "failed_parcels": list(failed),
                    "attempts": attempt,
                    "cache_hit": False,
                }
                job.status = "failed"
                job.error_summary = f"Batch fetch failed after {attempt} attempts: {exc}"
                job.output_ref = output
                job.finished_at = datetime.now(UTC)
                return BatchIngestionResult(
                    job_type=job_type,
                    idempotency_key=batch_key,
                    status=job.status,
                    raw_object_key=None,
                    observations_upserted=0,
                    failed_parcels=failed,
                    cache_hit=False,
                )
    if batch_result is None:
        raise RuntimeError(f"Batch ingestion ended without a result: {last_error}")

    by_ref = {result.parcel_ref: result for result in batch_result.parcel_results}
    upserted = 0
    failures: list[dict[str, str]] = []
    for parcel in parcel_inputs:
        parcel_result = by_ref.get(parcel.parcel_ref)
        if parcel_result is None:
            failures.append({"parcel_ref": parcel.parcel_ref, "error": "No batch result for parcel"})
            continue
        if parcel_result.error:
            failures.append({"parcel_ref": parcel.parcel_ref, "error": parcel_result.error})
            continue
        try:
            begin_nested = getattr(db, "begin_nested", None)
            if begin_nested is None:
                upserted += upsert_observations(
                    db,
                    parcel.parcel_id,
                    AdapterResult(
                        parcel_ref=parcel.parcel_ref,
                        source=batch_result.source,
                        observations=parcel_result.observations,
                        raw_object_key=batch_result.raw_object_key,
                        cache_hit=batch_result.cache_hit,
                        coverage_metadata=parcel_result.coverage_metadata,
                    ),
                )
            else:
                with begin_nested():
                    upserted += upsert_observations(
                        db,
                        parcel.parcel_id,
                        AdapterResult(
                            parcel_ref=parcel.parcel_ref,
                            source=batch_result.source,
                            observations=parcel_result.observations,
                            raw_object_key=batch_result.raw_object_key,
                            cache_hit=batch_result.cache_hit,
                            coverage_metadata=parcel_result.coverage_metadata,
                        ),
                    )
        except Exception as exc:  # noqa: BLE001 - persist other parcels even if one upsert fails
            failures.append({"parcel_ref": parcel.parcel_ref, "error": str(exc)})

    output = {
        "raw_object_key": batch_result.raw_object_key,
        "observations_upserted": upserted,
        "failed_parcels": failures,
        "attempts": job.attempt,
        "cache_hit": batch_result.cache_hit,
        "coverage_metadata": batch_result.coverage_metadata,
    }
    job.status = "succeeded"
    job.error_summary = f"{len(failures)} parcel(s) failed" if failures else None
    job.output_ref = output
    job.finished_at = datetime.now(UTC)
    return BatchIngestionResult(
        job_type=job_type,
        idempotency_key=batch_key,
        status=job.status,
        raw_object_key=batch_result.raw_object_key,
        observations_upserted=upserted,
        failed_parcels=tuple(failures),
        cache_hit=batch_result.cache_hit,
    )
