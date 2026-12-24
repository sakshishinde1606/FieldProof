from __future__ import annotations

import logging
from collections.abc import Mapping
from csv import DictWriter
from datetime import UTC, datetime
from io import StringIO
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from geoalchemy2.shape import to_shape
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.api.dependencies import require_role
from app.core.config import get_settings
from app.db.session import get_db
from app.models import Assessment, AuditEvent, Claim, JobRun, Observation, Parcel, Review, User
from app.schemas.claims import (
    AssessmentJobResponse,
    AssessmentResponse,
    AuditEventResponse,
    ClaimDetailResponse,
    ClaimQueueItem,
    ClaimQueueResponse,
    ClaimResponse,
    ObservationResponse,
    ParcelEvidenceResponse,
    QueueAssessmentResponse,
    ReviewCreate,
    ReviewResponse,
)
from app.services.assessment_service import record_review
from app.services.evidence_report import render_evidence_pdf

router = APIRouter(prefix="/claims", tags=["claims"])

logger = logging.getLogger(__name__)

CLAIM_STATUSES = {"submitted", "under_review", "closed", "withdrawn"}
RISK_BANDS = {"low", "medium", "high", "critical", "insufficient_data"}
MAX_CSV_EXPORT_ROWS = 1000


@router.get("/exports/claims.csv")
def export_claim_queue_csv(
    status_filter: str | None = Query(default=None, alias="status"),
    risk_band: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(require_role("analyst", "admin")),
) -> Response:
    if status_filter is not None and status_filter not in CLAIM_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid claim status")
    if risk_band is not None and risk_band not in RISK_BANDS:
        raise HTTPException(status_code=400, detail="Invalid risk band")
    statement = _claim_join_statement()
    if status_filter is not None:
        statement = statement.where(Claim.status == status_filter)
    if risk_band is not None:
        statement = statement.where(Assessment.risk_band == risk_band)
    rows = db.execute(
        statement.order_by(Assessment.score.desc().nullslast(), Claim.id).limit(MAX_CSV_EXPORT_ROWS)
    ).all()
    output = StringIO(newline="")
    columns = [
        "claim_id",
        "policy_ref",
        "parcel_ref",
        "district",
        "crop",
        "loss_date",
        "claim_date",
        "status",
        "score",
        "risk_band",
        "confidence",
        "cohort_percentile",
    ]
    writer = DictWriter(output, fieldnames=columns)
    writer.writeheader()
    for claim, parcel, assessment in rows:
        writer.writerow(
            {
                "claim_id": claim.id,
                "policy_ref": claim.policy_ref,
                "parcel_ref": parcel.parcel_ref,
                "district": parcel.district,
                "crop": claim.claimed_crop,
                "loss_date": claim.loss_date,
                "claim_date": claim.claim_date,
                "status": claim.status,
                "score": assessment.score if assessment else "",
                "risk_band": assessment.risk_band if assessment else "",
                "confidence": assessment.confidence if assessment else "",
                "cohort_percentile": getattr(assessment, "cohort_percentile", None) if assessment else "",
            }
        )
    return Response(
        output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=fieldproof-claims.csv"},
    )


def _latest_assessment_at() -> Any:
    return (
        select(func.max(Assessment.assessed_at))
        .where(Assessment.claim_id == Claim.id)
        .correlate(Claim)
        .scalar_subquery()
    )


def _claim_join_statement():
    latest_assessed_at = _latest_assessment_at()
    return (
        select(Claim, Parcel, Assessment)
        .join(Parcel, Parcel.id == Claim.parcel_id)
        .outerjoin(
            Assessment,
            and_(
                Assessment.claim_id == Claim.id,
                Assessment.assessed_at == latest_assessed_at,
            ),
        )
    )


def _geojson_geometry(value: Any) -> dict[str, Any]:
    if isinstance(value, Mapping):
        if value.get("type") == "Feature":
            value = value.get("geometry")
        return dict(value)
    if hasattr(value, "__geo_interface__"):
        return dict(value.__geo_interface__)
    return dict(to_shape(value).__geo_interface__)


def _claim_response(claim: Claim) -> ClaimResponse:
    return ClaimResponse.model_validate(claim)


def _queue_assessment(assessment: Assessment | None) -> QueueAssessmentResponse | None:
    if assessment is None:
        return None
    return QueueAssessmentResponse.model_validate(assessment)


def _assessment_response(assessment: Assessment | None) -> AssessmentResponse | None:
    if assessment is None:
        return None
    return AssessmentResponse(
        id=assessment.id,
        assessed_at=assessment.assessed_at,
        score=assessment.score,
        risk_band=assessment.risk_band,
        confidence=assessment.confidence,
        component_scores=assessment.component_scores or {},
        flags=assessment.rule_flags or [],
        feature_values=assessment.feature_values or {},
        missing_inputs=assessment.missing_inputs or [],
        scoring_version=assessment.scoring_version,
        config_hash=assessment.config_hash,
        input_hash=assessment.input_hash,
        cohort_percentile=getattr(assessment, "cohort_percentile", None),
        model_version=getattr(assessment, "model_version", None),
    )


def _parcel_response(parcel: Parcel) -> ParcelEvidenceResponse:
    return ParcelEvidenceResponse(
        id=parcel.id,
        parcel_ref=parcel.parcel_ref,
        geometry=_geojson_geometry(parcel.geom),
        area_ha=parcel.area_ha,
        district=parcel.district,
        crop=parcel.crop,
        season=parcel.season,
        metadata=parcel.metadata_json or {},
    )


def _observation_response(observation: Observation) -> ObservationResponse:
    return ObservationResponse(
        id=observation.id,
        window_start=observation.window_start,
        window_end=observation.window_end,
        source=observation.source,
        composite_id=observation.composite_id,
        mean_ndvi=observation.mean_ndvi,
        valid_pixel_pct=observation.valid_pixel_pct,
        cloud_free_obs_count=observation.cloud_free_obs_count,
        coverage_metadata=observation.feature_metadata or {},
    )


@router.get("", response_model=ClaimQueueResponse)
def list_claims(
    status_filter: str | None = Query(default=None, alias="status"),
    risk_band: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    cursor: str | None = Query(default=None, description="Opaque offset returned as next_cursor"),
    db: Session = Depends(get_db),
    _: User = Depends(require_role("analyst", "admin")),
) -> ClaimQueueResponse:
    if status_filter is not None and status_filter not in CLAIM_STATUSES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid claim status")
    if risk_band is not None and risk_band not in RISK_BANDS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid risk band")
    try:
        offset = int(cursor or "0")
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid cursor") from None
    if offset < 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid cursor")

    statement = _claim_join_statement()
    if status_filter is not None:
        statement = statement.where(Claim.status == status_filter)
    if risk_band is not None:
        statement = statement.where(Assessment.risk_band == risk_band)
    statement = statement.order_by(Assessment.score.desc().nullslast(), Claim.id).offset(offset).limit(limit + 1)
    rows = db.execute(statement).all()
    has_more = len(rows) > limit
    rows = rows[:limit]
    items = [
        ClaimQueueItem(
            id=claim.id,
            policy_ref=claim.policy_ref,
            parcel_id=claim.parcel_id,
            district=parcel.district,
            claimed_crop=claim.claimed_crop,
            loss_date=claim.loss_date,
            claim_date=claim.claim_date,
            status=claim.status,
            latest_assessment=_queue_assessment(assessment),
        )
        for claim, parcel, assessment in rows
    ]
    return ClaimQueueResponse(
        items=items,
        next_cursor=str(offset + limit) if has_more else None,
    )


@router.get("/{claim_id}", response_model=ClaimDetailResponse)
def get_claim(
    claim_id: UUID,
    db: Session = Depends(get_db),
    _: User = Depends(require_role("analyst", "admin")),
) -> ClaimDetailResponse:
    row = db.execute(_claim_join_statement().where(Claim.id == claim_id)).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found")
    claim, parcel, assessment = row
    observations = db.scalars(
        select(Observation)
        .where(Observation.parcel_id == parcel.id)
        .order_by(Observation.window_start, Observation.window_end, Observation.source)
    ).all()
    reviews = db.scalars(
        select(Review).where(Review.claim_id == claim.id).order_by(Review.created_at.desc(), Review.id)
    ).all()
    return ClaimDetailResponse(
        claim=_claim_response(claim),
        parcel=_parcel_response(parcel),
        assessment=_assessment_response(assessment),
        observations=[_observation_response(item) for item in observations],
        reviews=reviews,
    )


@router.get("/{claim_id}/evidence.pdf")
def download_claim_evidence_pdf(
    claim_id: UUID,
    db: Session = Depends(get_db),
    _: User = Depends(require_role("analyst", "admin")),
) -> Response:
    row = db.execute(_claim_join_statement().where(Claim.id == claim_id)).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Claim not found")
    claim, parcel, assessment = row
    observations = db.scalars(
        select(Observation)
        .where(Observation.parcel_id == parcel.id)
        .order_by(Observation.window_start, Observation.window_end, Observation.source)
    ).all()
    reviews = db.scalars(select(Review).where(Review.claim_id == claim.id).order_by(Review.created_at, Review.id)).all()
    review_values = [ReviewResponse.model_validate(review).model_dump(mode="json") for review in reviews]
    observation_values = [_observation_response(item).model_dump(mode="json") for item in observations]
    pdf = render_evidence_pdf(
        _claim_response(claim).model_dump(mode="json"),
        _parcel_response(parcel).model_dump(mode="json"),
        _assessment_response(assessment).model_dump(mode="json") if assessment else None,
        review_values,
        observation_values,
    )
    return Response(
        pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=claim-{claim_id}-evidence.pdf"},
    )


@router.get("/{claim_id}/assessments", response_model=list[AssessmentResponse])
def list_claim_assessments(
    claim_id: UUID,
    db: Session = Depends(get_db),
    _: User = Depends(require_role("analyst", "admin")),
) -> list[AssessmentResponse]:
    if db.scalar(select(Claim.id).where(Claim.id == claim_id)) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found")
    assessments = db.scalars(
        select(Assessment).where(Assessment.claim_id == claim_id).order_by(Assessment.assessed_at.desc(), Assessment.id)
    ).all()
    return [AssessmentResponse.model_validate(item) for item in assessments]


@router.get("/{claim_id}/audit-events", response_model=list[AuditEventResponse])
def list_claim_audit_events(
    claim_id: UUID,
    db: Session = Depends(get_db),
    _: User = Depends(require_role("analyst", "admin")),
) -> list[AuditEventResponse]:
    if db.scalar(select(Claim.id).where(Claim.id == claim_id)) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found")
    events = db.scalars(
        select(AuditEvent)
        .where(AuditEvent.entity_type == "claim", AuditEvent.entity_id == claim_id)
        .order_by(AuditEvent.occurred_at.desc(), AuditEvent.id)
    ).all()
    return [AuditEventResponse.model_validate(item) for item in events]


@router.post("/{claim_id}/assessments", response_model=AssessmentJobResponse, status_code=status.HTTP_202_ACCEPTED)
def request_assessment(
    claim_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(require_role("analyst", "admin")),
) -> AssessmentJobResponse:
    if db.scalar(select(Claim.id).where(Claim.id == claim_id)) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found")
    job = JobRun(
        job_type="claim_assessment",
        status="queued",
        idempotency_key=str(uuid4()),
        input_ref={"claim_id": str(claim_id), "actor_id": str(user.id)},
        output_ref={},
    )
    db.add(job)
    db.flush()
    db.commit()
    from app.worker.tasks import run_assessment_job

    try:
        if get_settings().celery_task_always_eager:
            run_assessment_job.run(str(job.id))
            db.refresh(job)
        else:
            run_assessment_job.delay(str(job.id))
    except Exception as exc:
        logger.exception(
            "assessment job execution failed",
            extra={"event": "assessment.job.dispatch_failed", "job_id": str(job.id), "error_type": type(exc).__name__},
        )
        db.rollback()
        db.refresh(job)
        if job.status not in {"succeeded", "failed"}:
            job.status = "failed"
            job.error_summary = f"{type(exc).__name__}: {exc}"[:1000]
            job.finished_at = datetime.now(UTC)
            db.commit()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Assessment failed: {type(exc).__name__}: {exc}",
        ) from exc
    return AssessmentJobResponse(job_id=job.id, status=job.status)


@router.get("/{claim_id}/reviews", response_model=list[ReviewResponse])
def list_claim_reviews(
    claim_id: UUID,
    db: Session = Depends(get_db),
    _: User = Depends(require_role("analyst", "admin")),
) -> list[ReviewResponse]:
    if db.scalar(select(Claim.id).where(Claim.id == claim_id)) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found")
    reviews = db.scalars(
        select(Review).where(Review.claim_id == claim_id).order_by(Review.created_at.desc(), Review.id)
    ).all()
    return [ReviewResponse.model_validate(review) for review in reviews]


@router.post("/{claim_id}/reviews", response_model=ReviewResponse, status_code=status.HTTP_201_CREATED)
def create_claim_review(
    claim_id: UUID,
    payload: ReviewCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_role("analyst", "admin")),
) -> ReviewResponse:
    if db.scalar(select(Claim.id).where(Claim.id == claim_id)) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found")
    try:
        review = record_review(db, claim_id, payload.assessment_id, user.id, payload.decision, payload.notes)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from None
    db.commit()
    db.refresh(review)
    return ReviewResponse.model_validate(review)
