"""Persist immutable assessment snapshots and their audit events."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Assessment, AuditEvent, Claim, Observation, Parcel, Review
from app.services.scoring import load_scoring_config, score_claim


def assess_claim(db: Session, claim_id: UUID, actor_id: UUID | None = None) -> Assessment:
    claim = db.get(Claim, claim_id)
    if claim is None:
        raise LookupError(f"Claim {claim_id} does not exist")
    parcel = db.get(Parcel, claim.parcel_id)
    if parcel is None:
        raise LookupError(f"Parcel for claim {claim_id} does not exist")
    observations = db.scalars(
        select(Observation).where(Observation.parcel_id == parcel.id).order_by(Observation.window_start, Observation.id)
    ).all()
    nearby_claims = db.scalars(
        select(Claim).where(Claim.parcel_id == parcel.id, Claim.id != claim.id).order_by(Claim.id)
    ).all()
    nearby_rows = db.execute(
        select(Claim, Parcel.area_ha)
        .join(Parcel, Parcel.id == Claim.parcel_id)
        .where(
            Claim.id != claim.id,
            Parcel.id != parcel.id,
            func.ST_DWithin(
                func.ST_Transform(Parcel.geom, 32643),
                func.ST_Transform(parcel.geom, 32643),
                int(load_scoring_config()["neighborhood"]["radius_m"]),
            ),
        )
        .order_by(Claim.parcel_id, Claim.id)
    ).all()
    claim_values = {
        "id": str(claim.id),
        "loss_date": claim.loss_date,
        "claim_date": claim.claim_date,
        "claimed_area_ha": float(claim.claimed_area_ha),
        "claimed_loss_pct": float(claim.claimed_loss_pct),
    }
    parcel_values = {"id": str(parcel.id), "area_ha": float(parcel.area_ha)}
    observation_values = [
        {
            "id": str(item.id),
            "window_start": item.window_start,
            "window_end": item.window_end,
            "mean_ndvi": float(item.mean_ndvi) if item.mean_ndvi is not None else None,
            "valid_pixel_pct": float(item.valid_pixel_pct) if item.valid_pixel_pct is not None else None,
            "cloud_free_obs_count": item.cloud_free_obs_count,
        }
        for item in observations
    ]
    duplicate_values = [{"id": str(item.id), "loss_date": item.loss_date} for item in nearby_claims]
    neighborhood_by_parcel = {}
    for item, area_ha in nearby_rows:
        if float(area_ha) > 0:
            neighborhood_by_parcel.setdefault(
                item.parcel_id,
                {
                    "id": str(item.parcel_id),
                    "claimed_loss_pct": float(item.claimed_loss_pct),
                    "area_ratio": float(item.claimed_area_ha) / float(area_ha),
                },
            )
    neighborhood_values = list(neighborhood_by_parcel.values())
    result = score_claim(
        claim_values,
        parcel_values,
        observation_values,
        duplicate_claims=duplicate_values,
        neighborhood=neighborhood_values,
        isolation_cohort=neighborhood_values,
    )
    assessment = Assessment(
        claim_id=claim.id,
        score=result.score,
        risk_band=result.risk_band,
        confidence=result.confidence,
        component_scores=result.component_scores,
        rule_flags=result.flags,
        feature_values=result.feature_values,
        missing_inputs=result.missing_inputs,
        scoring_version=result.scoring_version,
        config_hash=result.config_hash,
        input_hash=result.input_hash,
        cohort_percentile=result.cohort_percentile,
        model_version=result.model_version,
        created_by=actor_id,
    )
    db.add(assessment)
    db.flush()
    db.add(
        AuditEvent(
            actor_id=actor_id,
            event_type="assessment.created",
            entity_type="claim",
            entity_id=claim.id,
            details={
                "assessment_id": str(assessment.id),
                "score": result.score,
                "risk_band": result.risk_band,
                "scoring_version": result.scoring_version,
                "config_hash": result.config_hash,
                "input_hash": result.input_hash,
                "flag_codes": [flag["code"] for flag in result.flags],
            },
        )
    )
    return assessment


def assessment_snapshot(assessment: Assessment) -> dict[str, Any]:
    return {
        "id": assessment.id,
        "assessed_at": assessment.assessed_at,
        "score": assessment.score,
        "risk_band": assessment.risk_band,
        "confidence": assessment.confidence,
        "component_scores": assessment.component_scores or {},
        "flags": assessment.rule_flags or [],
        "feature_values": assessment.feature_values or {},
        "missing_inputs": assessment.missing_inputs or [],
        "scoring_version": assessment.scoring_version,
        "config_hash": assessment.config_hash,
        "input_hash": assessment.input_hash,
        "cohort_percentile": assessment.cohort_percentile,
        "model_version": assessment.model_version,
    }


def record_review(
    db: Session, claim_id: UUID, assessment_id: UUID, reviewer_id: UUID, decision: str, notes: str | None
) -> Review:
    assessment = db.scalar(select(Assessment).where(Assessment.id == assessment_id, Assessment.claim_id == claim_id))
    if assessment is None:
        raise LookupError("Assessment does not belong to this claim")
    review = Review(
        claim_id=claim_id,
        assessment_id=assessment_id,
        reviewer_id=reviewer_id,
        decision=decision,
        notes=notes,
    )
    db.add(review)
    db.flush()
    db.add(
        AuditEvent(
            actor_id=reviewer_id,
            event_type="review.recorded",
            entity_type="claim",
            entity_id=claim_id,
            details={
                "review_id": str(review.id),
                "assessment_id": str(assessment_id),
                "decision": decision,
                "notes": notes,
            },
        )
    )
    return review
