from __future__ import annotations

import logging
from datetime import UTC, datetime
from uuid import UUID

from app.db.session import SessionLocal
from app.models import JobRun
from app.services.assessment_service import assess_claim
from app.worker.celery_app import celery_app

logger = logging.getLogger(__name__)


def _job_error_summary(exc: Exception) -> str:
    return f"{type(exc).__name__}: {exc}"[:1000]


@celery_app.task(bind=True, name="app.worker.tasks.run_assessment_job", max_retries=3)
def run_assessment_job(self, job_id: str) -> dict[str, str]:
    try:
        with SessionLocal.begin() as db:
            job = db.get(JobRun, UUID(job_id))
            if job is None:
                raise LookupError(f"Assessment job {job_id} does not exist")
            if job.status == "succeeded":
                logger.info(
                    "assessment job replay returned stored result",
                    extra={"event": "assessment.job.replayed", "job_id": job_id, "attempt": job.attempt},
                )
                return job.output_ref
            job.status = "running"
            job.attempt += 1
            job.started_at = datetime.now(UTC)
            logger.info(
                "assessment job started",
                extra={"event": "assessment.job.started", "job_id": job_id, "attempt": job.attempt},
            )
            assessment = assess_claim(
                db,
                UUID(job.input_ref["claim_id"]),
                UUID(job.input_ref["actor_id"]) if job.input_ref.get("actor_id") else None,
            )
            job.status = "succeeded"
            job.finished_at = datetime.now(UTC)
            job.error_summary = None
            job.output_ref = {"assessment_id": str(assessment.id)}
            logger.info(
                "assessment job completed",
                extra={
                    "event": "assessment.job.completed",
                    "job_id": job_id,
                    "assessment_id": str(assessment.id),
                    "attempt": job.attempt,
                },
            )
            return job.output_ref
    except Exception as exc:
        with SessionLocal.begin() as db:
            job = db.get(JobRun, UUID(job_id))
            if job is not None:
                job.error_summary = _job_error_summary(exc)
                job.status = "failed" if self.request.retries >= self.max_retries else "queued"
                if job.status == "failed":
                    job.finished_at = datetime.now(UTC)
                logger.warning(
                    "assessment job failed",
                    extra={
                        "event": "assessment.job.failed",
                        "job_id": job_id,
                        "attempt": job.attempt,
                        "retry_count": self.request.retries,
                        "terminal": job.status == "failed",
                        "error_type": type(exc).__name__,
                    },
                )
        if self.request.retries >= self.max_retries:
            raise
        raise self.retry(exc=exc, countdown=min(2**self.request.retries, 30)) from exc
