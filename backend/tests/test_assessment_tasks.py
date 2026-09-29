from contextlib import contextmanager
from types import SimpleNamespace
from uuid import uuid4

from app.models import JobRun
from app.worker.tasks import run_assessment_job


def test_assessment_task_updates_job_and_stores_assessment_id(monkeypatch):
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


def test_assessment_task_returns_completed_job_without_duplicate_assessment(monkeypatch):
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
    monkeypatch.setattr("app.worker.tasks.assess_claim", lambda *_: (_ for _ in ()).throw(AssertionError()))

    assert run_assessment_job.run(str(job_id)) == job.output_ref
