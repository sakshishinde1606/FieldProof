import logging
from contextlib import contextmanager
from types import SimpleNamespace
from uuid import uuid4

from app.models import JobRun
from app.worker.tasks import _job_error_summary, run_assessment_job


def test_assessment_task_updates_job_and_stores_assessment_id(monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    job_id = uuid4()
    claim_id = uuid4()
    actor_id = uuid4()
    job = SimpleNamespace(
        id=job_id,
        status="queued",
        input_ref={"claim_id": str(claim_id), "actor_id": str(actor_id)},
        output_ref={},
        attempt=0,
        started_at=None,
        finished_at=None,
        error_summary=None,
    )
    assessment = SimpleNamespace(id=uuid4())
    calls = []

    class FakeDB:
        def get(self, model, key):
            assert model is JobRun
            assert key == job_id
            return job

    @contextmanager
    def begin():
        yield FakeDB()

    monkeypatch.setattr("app.worker.tasks.SessionLocal.begin", begin)
    monkeypatch.setattr(
        "app.worker.tasks.assess_claim",
        lambda db, received_claim_id, received_actor_id: (
            calls.append((received_claim_id, received_actor_id)) or assessment
        ),
    )

    result = run_assessment_job.run(str(job_id))

    assert result == {"assessment_id": str(assessment.id)}
    assert calls == [(claim_id, actor_id)]
    assert job.status == "succeeded"
    assert job.attempt == 1
    assert job.finished_at is not None
    assert job.output_ref == result
    assert any(record.event == "assessment.job.started" and record.job_id == str(job_id) for record in caplog.records)
    assert any(record.event == "assessment.job.completed" for record in caplog.records)


def test_assessment_task_returns_completed_job_without_duplicate_assessment(monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    job_id = uuid4()
    job = SimpleNamespace(
        id=job_id,
        status="succeeded",
        output_ref={"assessment_id": str(uuid4())},
        input_ref={},
        attempt=1,
        started_at=None,
        finished_at=None,
        error_summary=None,
    )

    class FakeDB:
        def get(self, model, key):
            return job

    @contextmanager
    def begin():
        yield FakeDB()

    monkeypatch.setattr("app.worker.tasks.SessionLocal.begin", begin)
    scoring_calls = []
    monkeypatch.setattr("app.worker.tasks.assess_claim", lambda *_: scoring_calls.append(True))

    first_delivery = run_assessment_job.run(str(job_id))
    redelivery = run_assessment_job.run(str(job_id))

    assert first_delivery == redelivery == job.output_ref
    assert scoring_calls == []
    assert sum(record.event == "assessment.job.replayed" for record in caplog.records) == 2


def test_job_error_summary_includes_exception_type() -> None:
    from psycopg.errors import CheckViolation

    assert _job_error_summary(CheckViolation("band constraint")) == "CheckViolation: band constraint"
