from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import require_role
from app.db.session import get_db
from app.models import JobRun, User
from app.schemas.claims import JobRunResponse

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("/{job_id}", response_model=JobRunResponse)
def get_job(
    job_id: UUID,
    db: Session = Depends(get_db),
    _: User = Depends(require_role("analyst", "admin")),
) -> JobRunResponse:
    job = db.scalar(select(JobRun).where(JobRun.id == job_id))
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return JobRunResponse.model_validate(job)
