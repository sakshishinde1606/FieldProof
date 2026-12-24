from datetime import UTC, date, datetime
from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient
from shapely.geometry import box

from app.api.dependencies import current_user
from app.db.session import get_db
from app.main import app


class FakeResult:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows

    def first(self):
        return self.rows[0] if self.rows else None


class FakeScalarResult:
    def __init__(self, values):
        self.values = values

    def all(self):
        return self.values


class FakeDB:
    def __init__(self, row, observations, reviews=None):
        self.row = row
        self.observations = observations
        self.reviews = reviews or []
        self.scalar_calls = 0
        self.statements = []

    def execute(self, statement):
        self.statements.append(str(statement))
        return FakeResult([self.row])

    def scalars(self, statement):
        self.statements.append(str(statement))
        self.scalar_calls += 1
        return FakeScalarResult(self.observations if self.scalar_calls == 1 else self.reviews)


def evidence_objects():
    claim_id = uuid4()
    parcel_id = uuid4()
    assessment_id = uuid4()
    claim = SimpleNamespace(
        id=claim_id,
        policy_ref="SYNTH-C-0001",
        parcel_id=parcel_id,
        claimed_crop="wheat",
        loss_date=date(2025, 1, 15),
        claim_date=date(2025, 1, 20),
        claimed_area_ha=3.5,
        claimed_loss_pct=72.0,
        status="submitted",
        source_ref=None,
    )
    parcel = SimpleNamespace(
        id=parcel_id,
        parcel_ref="SYNTH-P-001",
        geom=box(75.7, 30.7, 75.703, 30.703),
        area_ha=4.0,
        district="Ludhiana",
        crop="wheat",
        season="rabi-2024-25",
        metadata_json={"synthetic": True},
    )
    assessment = SimpleNamespace(
        id=assessment_id,
        assessed_at=datetime(2025, 2, 1, tzinfo=UTC),
        score=87.5,
        risk_band="high",
        confidence=91.0,
        component_scores={"ndvi": 92.0},
        rule_flags=[{"code": "ndvi_drop", "severity": "high", "explanation": "Stored NDVI dropped"}],
        feature_values={"ndvi_delta": -0.41},
        missing_inputs=[],
        scoring_version="v1",
        config_hash="b" * 64,
        input_hash="a" * 64,
    )
    observation = SimpleNamespace(
        id=uuid4(),
        window_start=date(2025, 1, 1),
        window_end=date(2025, 1, 31),
        source="sentinel2_fixture",
        composite_id="fixture-2025-01",
        mean_ndvi=0.31,
        valid_pixel_pct=91.7,
        cloud_free_obs_count=3,
        feature_metadata={"fixture": True, "scale_m": 10},
    )
    return claim_id, claim, parcel, assessment, observation


def test_claim_queue_filters_status_and_risk_and_returns_latest_assessment():
    claim_id, claim, parcel, assessment, _ = evidence_objects()
    db = FakeDB((claim, parcel, assessment), [])
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(role="analyst", is_active=True)
    try:
        response = TestClient(app).get(
            "/api/v1/claims",
            params={"status": "submitted", "risk_band": "high", "limit": 1},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload["items"][0]["id"] == str(claim_id)
    assert payload["items"][0]["latest_assessment"]["risk_band"] == "high"
    assert "claims.status" in db.statements[0]
    assert "assessments.risk_band" in db.statements[0]
    assert "assessments.score DESC" in db.statements[0]


def test_claim_queue_accepts_insufficient_data_risk_filter():
    _, claim, parcel, assessment, _ = evidence_objects()
    assessment.risk_band = "insufficient_data"
    db = FakeDB((claim, parcel, assessment), [])
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(role="analyst", is_active=True)
    try:
        response = TestClient(app).get("/api/v1/claims", params={"risk_band": "insufficient_data"})
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()["items"][0]["latest_assessment"]["risk_band"] == "insufficient_data"


def test_claim_detail_returns_stored_geojson_ndvi_coverage_and_flags_without_gee():
    claim_id, claim, parcel, assessment, observation = evidence_objects()
    db = FakeDB((claim, parcel, assessment), [observation])
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(role="admin", is_active=True)
    try:
        response = TestClient(app).get(f"/api/v1/claims/{claim_id}")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload["claim"]["policy_ref"] == "SYNTH-C-0001"
    assert payload["parcel"]["geometry"]["type"] == "Polygon"
    assert payload["parcel"]["metadata"]["synthetic"] is True
    assert payload["observations"][0]["mean_ndvi"] == 0.31
    assert payload["observations"][0]["coverage_metadata"] == {"fixture": True, "scale_m": 10}
    assert payload["assessment"]["flags"][0]["code"] == "ndvi_drop"
    assert payload["assessment"]["config_hash"] == "b" * 64
    assert payload["disclaimer"] == "Ranking for analyst review; not proof of fraud."
    assert payload["reviews"] == []


def test_claim_routes_require_analyst_or_admin_role():
    _, claim, parcel, assessment, _ = evidence_objects()
    db = FakeDB((claim, parcel, assessment), [])
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(role="reviewer", is_active=True)
    try:
        response = TestClient(app).get("/api/v1/claims")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 403


def test_scenario_benchmark_api_returns_synthetic_metrics_to_analysts():
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(role="analyst", is_active=True)
    try:
        response = TestClient(app).get("/api/v1/benchmarks/scenarios")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload["result_type"] == "synthetic scenario results"
    assert payload["metrics"]["precision_at_k"] == 1.0
    assert payload["missing_data_rate"] == 0.2
    assert "not real-world fraud accuracy" in payload["disclaimer"]
    assert "do not estimate operational performance" in payload["interpretation_note"]


def test_claim_queue_csv_export_has_score_and_synthetic_safe_columns():
    _, claim, parcel, assessment, _ = evidence_objects()
    assessment.risk_band = "insufficient_data"
    db = FakeDB((claim, parcel, assessment), [])
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(role="analyst", is_active=True)
    try:
        response = TestClient(app).get("/api/v1/claims/exports/claims.csv", params={"risk_band": "insufficient_data"})
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "cohort_percentile" in response.text
    assert "SYNTH-C-0001" in response.text
    assert "insufficient_data" in response.text


def test_export_routes_require_analyst_or_admin_role():
    _, claim, parcel, assessment, _ = evidence_objects()
    db = FakeDB((claim, parcel, assessment), [])
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(role="reviewer", is_active=True)
    try:
        response = TestClient(app).get("/api/v1/claims/exports/claims.csv")
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 403
    assert db.statements == []


def test_claim_assessment_and_audit_history_are_readable():
    claim_id, _, _, assessment, _ = evidence_objects()
    assessment.config_hash = "b" * 64
    event = SimpleNamespace(
        id=uuid4(),
        actor_id=uuid4(),
        event_type="assessment.created",
        entity_type="claim",
        entity_id=claim_id,
        occurred_at=datetime(2025, 2, 1, tzinfo=UTC),
        request_id=None,
        details={"assessment_id": str(assessment.id)},
    )

    class HistoryDB:
        def scalar(self, statement):
            return claim_id

        def scalars(self, statement):
            sql = str(statement)
            return FakeScalarResult([assessment] if "assessments" in sql else [event])

    app.dependency_overrides[get_db] = lambda: HistoryDB()
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(role="analyst", is_active=True)
    try:
        assessment_response = TestClient(app).get(f"/api/v1/claims/{claim_id}/assessments")
        audit_response = TestClient(app).get(f"/api/v1/claims/{claim_id}/audit-events")
    finally:
        app.dependency_overrides.clear()

    assert assessment_response.status_code == 200
    assert assessment_response.json()[0]["config_hash"] == "b" * 64
    assert audit_response.status_code == 200
    assert audit_response.json()[0]["event_type"] == "assessment.created"


def test_assessment_request_queues_celery_job(monkeypatch):
    claim_id, *_ = evidence_objects()
    user_id = uuid4()
    added = []

    class JobDB:
        def scalar(self, statement):
            return claim_id

        def add(self, item):
            added.append(item)

        def flush(self):
            added[-1].id = uuid4()

        def commit(self):
            pass

    enqueued = []
    monkeypatch.setattr("app.worker.tasks.run_assessment_job.delay", lambda job_id: enqueued.append(job_id))
    app.dependency_overrides[get_db] = lambda: JobDB()
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(id=user_id, role="analyst", is_active=True)
    try:
        response = TestClient(app).post(f"/api/v1/claims/{claim_id}/assessments")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 202
    assert added[0].job_type == "claim_assessment"
    assert added[0].input_ref == {"claim_id": str(claim_id), "actor_id": str(user_id)}
    assert enqueued == [str(added[0].id)]


def test_review_action_is_bound_to_assessment_and_audited():
    claim_id, _, _, assessment, _ = evidence_objects()
    actor_id = uuid4()
    added = []

    class ReviewDB:
        def __init__(self):
            self.scalar_calls = 0

        def scalar(self, statement):
            self.scalar_calls += 1
            return claim_id if self.scalar_calls == 1 else assessment

        def add(self, item):
            added.append(item)

        def flush(self):
            added[-1].id = uuid4()

        def commit(self):
            pass

        def refresh(self, item):
            item.created_at = datetime(2025, 2, 2, tzinfo=UTC)

    app.dependency_overrides[get_db] = lambda: ReviewDB()
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(id=actor_id, role="analyst", is_active=True)
    try:
        response = TestClient(app).post(
            f"/api/v1/claims/{claim_id}/reviews",
            json={
                "assessment_id": str(assessment.id),
                "decision": "field_visit_required",
                "notes": "Verify the parcel in person.",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    assert response.json()["decision"] == "field_visit_required"
    assert added[0].assessment_id == assessment.id
    assert added[1].event_type == "review.recorded"
    assert added[1].actor_id == actor_id
    assert added[1].details["decision"] == "field_visit_required"


def test_review_rejects_assessment_from_another_claim():
    claim_id, _, _, assessment, _ = evidence_objects()
    other_claim_id = uuid4()

    class ReviewDB:
        def __init__(self):
            self.scalar_calls = 0

        def scalar(self, statement):
            self.scalar_calls += 1
            return claim_id if self.scalar_calls == 1 else None

    app.dependency_overrides[get_db] = lambda: ReviewDB()
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(id=uuid4(), role="analyst", is_active=True)
    try:
        response = TestClient(app).post(
            f"/api/v1/claims/{other_claim_id}/reviews",
            json={"assessment_id": str(assessment.id), "decision": "clear"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 404


class EagerJobDB:
    def __init__(self, claim_id):
        self.claim_id = claim_id
        self.job = None
        self.final_status = "succeeded"

    def scalar(self, statement):
        return self.claim_id

    def add(self, item):
        self.job = item

    def flush(self):
        self.job.id = uuid4()

    def commit(self):
        pass

    def rollback(self):
        pass

    def refresh(self, item):
        item.status = self.final_status


def test_assessment_request_runs_eagerly_and_returns_completed_status(monkeypatch):
    claim_id, *_ = evidence_objects()
    db = EagerJobDB(claim_id)
    executed = []
    monkeypatch.setattr("app.api.claims.get_settings", lambda: SimpleNamespace(celery_task_always_eager=True))
    monkeypatch.setattr(
        "app.worker.tasks.run_assessment_job.run",
        lambda job_id: executed.append(job_id) or {"assessment_id": str(uuid4())},
    )
    monkeypatch.setattr(
        "app.worker.tasks.run_assessment_job.delay",
        lambda job_id: (_ for _ in ()).throw(AssertionError("delay should not be called")),
    )
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(id=uuid4(), role="analyst", is_active=True)
    try:
        response = TestClient(app).post(f"/api/v1/claims/{claim_id}/assessments")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 202
    assert response.json()["status"] == "succeeded"
    assert executed == [str(db.job.id)]


def test_assessment_request_surfaces_eager_failure_and_marks_job_failed(monkeypatch):
    claim_id, *_ = evidence_objects()
    db = EagerJobDB(claim_id)
    db.final_status = "queued"

    def fail(job_id):
        raise RuntimeError("no SRID configured")

    monkeypatch.setattr("app.api.claims.get_settings", lambda: SimpleNamespace(celery_task_always_eager=True))
    monkeypatch.setattr("app.worker.tasks.run_assessment_job.run", fail)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(id=uuid4(), role="analyst", is_active=True)
    try:
        response = TestClient(app).post(f"/api/v1/claims/{claim_id}/assessments")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 500
    assert "no SRID configured" in response.json()["detail"]
    assert db.job.status == "failed"
    assert "no SRID configured" in db.job.error_summary
