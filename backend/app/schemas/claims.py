from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ClaimResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    policy_ref: str
    parcel_id: UUID
    claimed_crop: str
    loss_date: date
    claim_date: date
    claimed_area_ha: float
    claimed_loss_pct: float
    status: str
    source_ref: str | None = None


class AssessmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    assessed_at: datetime
    score: float
    risk_band: str
    confidence: float
    component_scores: dict[str, Any] = Field(default_factory=dict)
    flags: list[Any] = Field(default_factory=list)
    feature_values: dict[str, Any] = Field(default_factory=dict)
    missing_inputs: list[Any] = Field(default_factory=list)
    scoring_version: str
    config_hash: str
    input_hash: str
    cohort_percentile: float | None = None
    model_version: str | None = None


class QueueAssessmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    score: float
    risk_band: str
    confidence: float
    scoring_version: str
    assessed_at: datetime


class ClaimQueueItem(BaseModel):
    id: UUID
    policy_ref: str
    parcel_id: UUID
    district: str
    claimed_crop: str
    loss_date: date
    claim_date: date
    status: str
    latest_assessment: QueueAssessmentResponse | None = None


class ClaimQueueResponse(BaseModel):
    items: list[ClaimQueueItem]
    next_cursor: str | None = None


class ParcelEvidenceResponse(BaseModel):
    id: UUID
    parcel_ref: str
    geometry: dict[str, Any]
    area_ha: float
    district: str
    crop: str
    season: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class ObservationResponse(BaseModel):
    id: UUID
    window_start: date
    window_end: date
    source: str
    composite_id: str | None = None
    mean_ndvi: float | None = None
    valid_pixel_pct: float | None = None
    cloud_free_obs_count: int
    coverage_metadata: dict[str, Any] = Field(default_factory=dict)


class ClaimDetailResponse(BaseModel):
    claim: ClaimResponse
    parcel: ParcelEvidenceResponse
    assessment: AssessmentResponse | None = None
    observations: list[ObservationResponse]
    reviews: list["ReviewResponse"] = Field(default_factory=list)
    disclaimer: str = "Ranking for analyst review; not proof of fraud."


class AuditEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    actor_id: UUID | None = None
    event_type: str
    entity_type: str
    entity_id: UUID | None = None
    occurred_at: datetime
    request_id: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class ReviewCreate(BaseModel):
    assessment_id: UUID
    decision: Literal["clear", "request_evidence", "field_visit_required"]
    notes: str | None = Field(default=None, max_length=4000)


class ReviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    claim_id: UUID
    assessment_id: UUID
    reviewer_id: UUID
    decision: str
    notes: str | None = None
    created_at: datetime


class AssessmentJobResponse(BaseModel):
    job_id: UUID
    status: str


class JobRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    job_type: str
    status: str
    attempt: int
    error_summary: str | None = None
    output_ref: dict[str, Any] = Field(default_factory=dict)
