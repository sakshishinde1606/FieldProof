import argparse
import json
from datetime import date, timedelta
from pathlib import Path

from geoalchemy2.shape import from_shape, to_shape
from shapely.geometry import box, shape, MultiPolygon
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import Claim, Parcel, User
from app.services.demo_fixtures import synthetic_parcel_archetype
from app.services.observation_ingestion import (
    BatchParcelInput,
    FixtureReplayAdapter,
    MinioRawResponseCache,
    ingest_observation_batch,
)
from app.services.pilot_ingestion import import_pilot_observations

SEASON = "rabi-2024-25"
DISTRICT = "Ludhiana"


def require_pilot_database() -> None:
    if "/fieldproof_pilot" not in get_settings().database_url:
        raise RuntimeError("Pilot commands require DATABASE_URL to target the isolated fieldproof_pilot database")


def default_fixture_path() -> Path:
    candidates = (
        Path("/data/fixtures/gee/parcel-observations.json"),
        Path("data/fixtures/gee/parcel-observations.json"),
        Path("../data/fixtures/gee/parcel-observations.json"),
    )
    return next((path for path in candidates if path.exists()), candidates[1])


def seed_demo() -> None:
    """Insert deterministic, synthetic demo records. Shapes are not real parcel boundaries."""
    settings = get_settings()
    with SessionLocal.begin() as db:
        admin = db.scalar(select(User).where(User.email == settings.demo_admin_email.lower()))
        if admin is None:
            db.add(
                User(
                    email=settings.demo_admin_email.lower(),
                    password_hash=hash_password(settings.demo_admin_password),
                    display_name="Demo Administrator",
                    role="admin",
                )
            )

        parcel_ids: list[tuple[str, float]] = []
        for index in range(40):
            ref = f"SYNTH-P-{index + 1:03d}"
            parcel = db.scalar(select(Parcel).where(Parcel.parcel_ref == ref))
            if parcel is None:
                col, row = index % 8, index // 8
                west = 75.70 + col * 0.008
                south = 30.70 + row * 0.008
                geom = MultiPolygon([box(west, south, west + 0.003, south + 0.003)])
                parcel = Parcel(
                    parcel_ref=ref,
                    geom=from_shape(geom, srid=4326),
                    area_ha=4.0,
                    district=DISTRICT,
                    crop="wheat",
                    season=SEASON,
                    metadata_json={"synthetic": True, "boundary_status": "illustrative_not_authoritative"},
                )
                db.add(parcel)
                db.flush()
            parcel_ids.append((str(parcel.id), float(parcel.area_ha)))

        for index in range(100):
            policy_ref = f"SYNTH-C-{index + 1:04d}"
            parcel_number = index % 40 + 1
            parcel_id, area_ha = parcel_ids[index % len(parcel_ids)]
            slot = index // 40
            archetype = synthetic_parcel_archetype(parcel_number)
            loss_day = date(2025, 1, 10) + timedelta(days=20 * slot)
            claimed_loss_pct = {
                "healthy_canopy_after_claimed_total_loss": 95.0,
                "observed_ndvi_drop": 82.0,
                "legitimate_weather_loss": 45.0,
                "cloudy_or_missing_data": 90.0,
            }[archetype]
            claim = db.scalar(select(Claim).where(Claim.policy_ref == policy_ref))
            if claim is None:
                claim = Claim(policy_ref=policy_ref, status="submitted")
                db.add(claim)
            claim.parcel_id = parcel_id
            claim.claimed_crop = "wheat"
            claim.loss_date = loss_day
            claim.claim_date = loss_day + timedelta(days=3)
            claim.claimed_area_ha = round(area_ha * (0.82 + slot * 0.06), 2)
            claim.claimed_loss_pct = claimed_loss_pct
            claim.metadata_json = {"synthetic_archetype": archetype}
    print("Seeded 40 synthetic parcels and 100 synthetic claims (no claimant PII).")


def import_geojson(path: Path, *, pilot: bool = False) -> None:
    """Import a FeatureCollection; each feature must include parcel_ref and area_ha properties."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("type") != "FeatureCollection" or not isinstance(payload.get("features"), list):
        raise ValueError("Input must be a GeoJSON FeatureCollection")
    imported = 0
    with SessionLocal.begin() as db:
        for feature in payload["features"]:
            properties = feature.get("properties") or {}
            ref = str(properties.get("parcel_ref", "")).strip()
            area = properties.get("area_ha")
            if not ref or area is None or float(area) <= 0:
                raise ValueError("Every feature needs non-empty parcel_ref and positive area_ha")
            raw_geometry = feature.get("geometry")
            if not raw_geometry or raw_geometry.get("type") not in {"Polygon", "MultiPolygon"}:
                raise ValueError(f"Parcel {ref} must have Polygon or MultiPolygon geometry")
            geometry = shape(raw_geometry)
            if geometry.geom_type == "Polygon":
                from shapely.geometry import MultiPolygon

                geometry = MultiPolygon([geometry])
            if geometry.geom_type != "MultiPolygon" or not geometry.is_valid or geometry.is_empty:
                raise ValueError(f"Parcel {ref} must have valid, non-empty Polygon/MultiPolygon geometry")
            if db.scalar(select(Parcel.id).where(Parcel.parcel_ref == ref)):
                raise ValueError(f"Parcel reference already exists: {ref}")
            db.add(
                Parcel(
                    parcel_ref=ref,
                    geom=from_shape(geometry, srid=4326),
                    area_ha=float(area),
                    district=str(properties.get("district", DISTRICT)),
                    crop=str(properties.get("crop", "wheat")),
                    season=str(properties.get("season", SEASON)),
                    metadata_json={
                        "import_source": path.name,
                        "synthetic": bool(properties.get("synthetic", False)),
                        **(
                            {
                                "pilot": True,
                                "boundary_status": "user_drawn_public_imagery",
                                "usage_rights": "approved_pilot_processing",
                            }
                            if pilot
                            else {}
                        ),
                    },
                )
            )
            imported += 1
    print(f"Imported {imported} parcels from {path}")


def import_pilot_parcel(path: Path) -> None:
    require_pilot_database()
    import_geojson(path, pilot=True)


def ingest_pilot_csv(csv_path: Path, parcel_ref: str) -> None:
    require_pilot_database()
    settings = get_settings()
    cache = MinioRawResponseCache.from_settings(settings)
    with SessionLocal.begin() as db:
        parcel = db.scalar(select(Parcel).where(Parcel.parcel_ref == parcel_ref))
        if parcel is None:
            raise ValueError(f"Unknown pilot parcel reference: {parcel_ref}")
        count = import_pilot_observations(db, parcel, csv_path, cache)
    print(json.dumps({"parcel_ref": parcel_ref, "source": "sentinel2_pilot", "observations_imported": count}))


def seed_pilot_claim(parcel_ref: str) -> None:
    require_pilot_database()
    with SessionLocal.begin() as db:
        parcel = db.scalar(select(Parcel).where(Parcel.parcel_ref == parcel_ref))
        if parcel is None:
            raise ValueError(f"Unknown pilot parcel reference: {parcel_ref}")
        policy_ref = "SYNTHETIC-LUDHIANA-001"
        existing = db.scalar(select(Claim).where(Claim.policy_ref == policy_ref))
        if existing is not None:
            raise ValueError(f"Pilot claim already exists: {policy_ref}")
        db.add(
            Claim(
                policy_ref=policy_ref,
                parcel_id=parcel.id,
                claimed_crop="wheat",
                loss_date=date(2025, 1, 18),
                claim_date=date(2025, 1, 21),
                claimed_area_ha=float(parcel.area_ha),
                claimed_loss_pct=90.0,
                status="submitted",
                source_ref="recorded_sentinel2_pilot",
                metadata_json={
                    "pilot": True,
                    "synthetic_claim": True,
                    "loss_not_ground_truth_verified": True,
                    "claimed_loss_is_synthetic": True,
                },
            )
        )
    print(f"Created synthetic pilot claim {policy_ref} for {parcel_ref}")


def create_pilot_user() -> None:
    require_pilot_database()
    settings = get_settings()
    with SessionLocal.begin() as db:
        email = settings.demo_admin_email.lower()
        if db.scalar(select(User.id).where(User.email == email)) is not None:
            raise ValueError(f"Pilot user already exists: {email}")
        db.add(
            User(
                email=email,
                password_hash=hash_password(settings.demo_admin_password),
                display_name="Pilot Administrator",
                role="admin",
            )
        )
    print(f"Created local pilot administrator {email}")


def synthetic_fixture_refs(fixture_path: Path) -> list[str]:
    payload = json.loads(fixture_path.read_text(encoding="utf-8"))
    parcel_profiles = payload.get("parcel_profiles")
    if not isinstance(parcel_profiles, dict) or not parcel_profiles:
        raise ValueError("Fixture does not define synthetic parcel profiles")
    return sorted(parcel_profiles)


def ingest_all_synthetic_observations(fixture_path: Path) -> None:
    fixture_refs = synthetic_fixture_refs(fixture_path)
    with SessionLocal.begin() as db:
        existing_refs = list(
            db.scalars(select(Parcel.parcel_ref).where(Parcel.parcel_ref.in_(fixture_refs)).order_by(Parcel.parcel_ref))
        )
    if not existing_refs:
        raise ValueError("No seeded synthetic parcels found; run seed-demo first")
    ingest_observations(existing_refs, fixture_path, "fixture", None, None)


def ingest_observations(
    parcel_refs: list[str] | str, fixture_path: Path, mode: str, start: date | None, end: date | None
) -> None:
    if isinstance(parcel_refs, str):
        parcel_refs = [parcel_refs]
    if mode == "live" and (start is None or end is None):
        raise ValueError("--start and --end are required for live batch ingestion")
    window_start = start or date(1900, 1, 1)
    window_end = end or date(2100, 12, 31)
    settings = get_settings()
    cache = MinioRawResponseCache.from_settings(settings)
    adapter = FixtureReplayAdapter(
        fixture_path,
        cache,
        gee_project=settings.gee_project,
        cloud_percentage=settings.gee_cloud_percentage,
        scale_m=settings.gee_scale_m,
        crs=settings.gee_crs,
    )
    with SessionLocal.begin() as db:
        parcel_inputs: list[BatchParcelInput] = []
        for parcel_ref in parcel_refs:
            parcel = db.scalar(select(Parcel).where(Parcel.parcel_ref == parcel_ref))
            if parcel is None:
                raise ValueError(f"Unknown parcel reference: {parcel_ref}")
            geometry = {"type": "Feature", "geometry": to_shape(parcel.geom).__geo_interface__}
            parcel_inputs.append(
                BatchParcelInput(
                    parcel_id=parcel.id,
                    parcel_ref=parcel_ref,
                    geometry=geometry if mode == "live" else None,
                )
            )
        result = ingest_observation_batch(db, adapter, parcel_inputs, start=window_start, end=window_end, mode=mode)
    print(
        json.dumps(
            {
                "parcel_refs": parcel_refs,
                "observations_upserted": result.observations_upserted,
                "raw_object_key": result.raw_object_key,
                "cache_hit": result.cache_hit,
                "failed_parcels": result.failed_parcels,
                "idempotency_key": result.idempotency_key,
                "status": result.status,
                "mode": mode,
            }
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(prog="fieldproof")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed-demo", help="Create deterministic synthetic demo users, parcels and claims")
    ingest_all = commands.add_parser(
        "ingest-all-synthetic-observations", help="Ingest deterministic fixture evidence for seeded synthetic parcels"
    )
    ingest_all.add_argument("--fixture", type=Path, default=default_fixture_path())
    importer = commands.add_parser("import-geojson", help="Import validated parcel GeoJSON")
    importer.add_argument("path", type=Path)
    pilot_importer = commands.add_parser(
        "import-pilot-parcel", help="Import an approved pilot parcel into the pilot database"
    )
    pilot_importer.add_argument("path", type=Path)
    pilot_observations = commands.add_parser(
        "ingest-pilot-observations", help="Import recorded Sentinel-2 pilot CSV observations"
    )
    pilot_observations.add_argument("csv_path", type=Path)
    pilot_observations.add_argument("--parcel-ref", required=True)
    pilot_claim = commands.add_parser("seed-pilot-claim", help="Create the synthetic pilot claim")
    pilot_claim.add_argument("--parcel-ref", required=True)
    commands.add_parser("create-pilot-user", help="Create the local pilot dashboard administrator")
    observations = commands.add_parser(
        "ingest-observations", help="Fetch fixture, replay cache, or live GEE observations into MinIO/PostGIS"
    )
    observations.add_argument("--parcel-ref", dest="parcel_refs", action="append")
    observations.add_argument("--fixture", type=Path, default=default_fixture_path())
    observations.add_argument("--mode", choices=("fixture", "replay", "live"), default="fixture")
    observations.add_argument("--start", type=date.fromisoformat)
    observations.add_argument("--end", type=date.fromisoformat)
    args = parser.parse_args()
    if args.command == "seed-demo":
        seed_demo()
    elif args.command == "import-geojson":
        import_geojson(args.path)
    elif args.command == "import-pilot-parcel":
        import_pilot_parcel(args.path)
    elif args.command == "ingest-pilot-observations":
        ingest_pilot_csv(args.csv_path, args.parcel_ref)
    elif args.command == "seed-pilot-claim":
        seed_pilot_claim(args.parcel_ref)
    elif args.command == "create-pilot-user":
        create_pilot_user()
    elif args.command == "ingest-all-synthetic-observations":
        ingest_all_synthetic_observations(args.fixture)
    elif args.command == "ingest-observations":
        ingest_observations(args.parcel_refs or ["SYNTH-P-001"], args.fixture, args.mode, args.start, args.end)


if __name__ == "__main__":
    main()
