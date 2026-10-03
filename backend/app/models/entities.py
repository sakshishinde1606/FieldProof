import uuid
from datetime import date, datetime
from typing import Any

from geoalchemy2 import Geometry
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import CITEXT, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(CITEXT, unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    display_name: Mapped[str] = mapped_column(String(160))
    role: Mapped[str] = mapped_column(String(20), default="analyst")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        CheckConstraint("role IN ('analyst','admin')", name="ck_users_role"),
        Index("ix_users_role_active", "role", "is_active"),
    )


class Parcel(Base):
    __tablename__ = "parcels"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    parcel_ref: Mapped[str] = mapped_column(String(80), unique=True)
    geom: Mapped[Any] = mapped_column(Geometry("MULTIPOLYGON", srid=4326, spatial_index=True), nullable=False)
    area_ha: Mapped[float] = mapped_column(Numeric(12, 4))
    district: Mapped[str] = mapped_column(String(100))
    crop: Mapped[str] = mapped_column(String(80))
    season: Mapped[str] = mapped_column(String(80))
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    __table_args__ = (
        CheckConstraint("area_ha > 0", name="ck_parcels_area_positive"),
        Index("ix_parcels_district_crop_season", "district", "crop", "season"),
    )


class Claim(Base):
    __tablename__ = "claims"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    policy_ref: Mapped[str] = mapped_column(String(100), index=True)
    parcel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("parcels.id", ondelete="RESTRICT"), index=True)
    claimed_crop: Mapped[str] = mapped_column(String(80))
    loss_date: Mapped[date] = mapped_column(Date)
    claim_date: Mapped[date] = mapped_column(Date)
    claimed_area_ha: Mapped[float] = mapped_column(Numeric(12, 4))
    claimed_loss_pct: Mapped[float] = mapped_column(Numeric(5, 2))
    status: Mapped[str] = mapped_column(String(24), default="submitted")
    source_ref: Mapped[str | None] = mapped_column(String(160))
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    __table_args__ = (
        CheckConstraint("claimed_area_ha > 0", name="ck_claims_area_positive"),
        CheckConstraint("claimed_loss_pct BETWEEN 0 AND 100", name="ck_claims_loss_range"),
        CheckConstraint("status IN ('submitted','under_review','closed','withdrawn')", name="ck_claims_status"),
        Index("ix_claims_status_claim_date", "status", "claim_date"),
        Index("ix_claims_parcel_loss_date", "parcel_id", "loss_date"),
    )


class Observation(Base):
    __tablename__ = "observations"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    parcel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("parcels.id", ondelete="RESTRICT"), index=True)
    window_start: Mapped[date] = mapped_column(Date)
    window_end: Mapped[date] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(40))
    composite_id: Mapped[str | None] = mapped_column(String(160))
    mean_ndvi: Mapped[float | None] = mapped_column(Numeric(6, 5))
    valid_pixel_pct: Mapped[float | None] = mapped_column(Numeric(5, 2))
    cloud_free_obs_count: Mapped[int] = mapped_column(Integer, default=0)
    rainfall_mm: Mapped[float | None] = mapped_column(Numeric(9, 2))
    temperature_anomaly_c: Mapped[float | None] = mapped_column(Numeric(7, 3))
    raw_object_key: Mapped[str | None] = mapped_column(Text)
    feature_metadata: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        UniqueConstraint("parcel_id", "window_start", "window_end", "source", name="uq_observation_window"),
        CheckConstraint("window_start <= window_end", name="ck_observation_window"),
        CheckConstraint("mean_ndvi IS NULL OR mean_ndvi BETWEEN -1 AND 1", name="ck_observation_ndvi"),
        CheckConstraint("valid_pixel_pct IS NULL OR valid_pixel_pct BETWEEN 0 AND 100", name="ck_observation_coverage"),
        CheckConstraint("cloud_free_obs_count >= 0", name="ck_observation_count"),
        Index("ix_observations_parcel_window", "parcel_id", "window_start"),
        Index("ix_observations_source", "source"),
    )


class Assessment(Base):
    __tablename__ = "assessments"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    claim_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("claims.id", ondelete="RESTRICT"), index=True)
    assessed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    score: Mapped[float] = mapped_column(Numeric(5, 2))
    risk_band: Mapped[str] = mapped_column(String(20))
    confidence: Mapped[float] = mapped_column(Numeric(5, 2))
    component_scores: Mapped[dict] = mapped_column(JSONB, default=dict)
    rule_flags: Mapped[list] = mapped_column(JSONB, default=list)
    feature_values: Mapped[dict] = mapped_column(JSONB, default=dict)
    missing_inputs: Mapped[list] = mapped_column(JSONB, default=list)
    scoring_version: Mapped[str] = mapped_column(String(80))
    config_hash: Mapped[str] = mapped_column(String(64))
    model_version: Mapped[str | None] = mapped_column(String(80))
    input_hash: Mapped[str] = mapped_column(String(64))
    cohort_percentile: Mapped[float | None] = mapped_column(Numeric(5, 2))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    __table_args__ = (
        UniqueConstraint("claim_id", "input_hash", "scoring_version", name="uq_assessment_replay"),
        CheckConstraint("score BETWEEN 0 AND 100", name="ck_assessment_score"),
        CheckConstraint("confidence BETWEEN 0 AND 100", name="ck_assessment_confidence"),
        CheckConstraint(
            "risk_band IN ('low','medium','high','critical','insufficient_data')", name="ck_assessment_band"
        ),
        Index("ix_assessments_claim_assessed", "claim_id", "assessed_at"),
        Index("ix_assessments_band_score", "risk_band", "score"),
    )


class Review(Base):
    __tablename__ = "reviews"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    claim_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("claims.id", ondelete="RESTRICT"), index=True)
    assessment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("assessments.id", ondelete="RESTRICT"))
    reviewer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    decision: Mapped[str] = mapped_column(String(32))
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        CheckConstraint("decision IN ('clear','request_evidence','field_visit_required')", name="ck_review_decision"),
        Index("ix_reviews_claim_created", "claim_id", "created_at"),
        Index("ix_reviews_reviewer", "reviewer_id"),
    )


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    event_type: Mapped[str] = mapped_column(String(80))
    entity_type: Mapped[str] = mapped_column(String(80))
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    request_id: Mapped[str | None] = mapped_column(String(100))
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    __table_args__ = (
        Index("ix_audit_entity_time", "entity_type", "entity_id", "occurred_at"),
        Index("ix_audit_actor_time", "actor_id", "occurred_at"),
        Index("ix_audit_event_time", "event_type", "occurred_at"),
    )


class JobRun(Base):
    __tablename__ = "job_runs"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_type: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(24), default="queued")
    idempotency_key: Mapped[str] = mapped_column(String(160))
    attempt: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_summary: Mapped[str | None] = mapped_column(Text)
    input_ref: Mapped[dict] = mapped_column(JSONB, default=dict)
    output_ref: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    __table_args__ = (
        UniqueConstraint("job_type", "idempotency_key", name="uq_job_idempotency"),
        CheckConstraint("status IN ('queued','running','succeeded','failed','cancelled')", name="ck_job_status"),
        CheckConstraint("attempt >= 0 AND max_attempts > 0", name="ck_job_attempts"),
        Index("ix_jobs_status_created", "status", "created_at"),
        Index("ix_jobs_type_created", "job_type", "created_at"),
    )
