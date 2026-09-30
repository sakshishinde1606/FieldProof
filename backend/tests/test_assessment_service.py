from datetime import date
from types import SimpleNamespace
from uuid import uuid4

from app.models import Assessment, AuditEvent
from app.services.assessment_service import assess_claim


class FakeScalars:
    def __init__(self, values):
        self.values = values

    def all(self):
        return self.values


class FakeSession:
    def __init__(self, claim, parcel, observations):
        self.objects = {claim.id: claim, parcel.id: parcel}
        self.results = [observations, []]
        self.added = []

    def get(self, model, key):
        return self.objects.get(key)

    def scalars(self, statement):
        return FakeScalars(self.results.pop(0))

    def execute(self, statement):
        return FakeScalars([])

    def add(self, obj):
        self.added.append(obj)

    def flush(self):
        self.added[-1].id = uuid4()


def test_each_assessment_appends_history_and_audit_event():
    parcel_id = uuid4()
    claim_id = uuid4()
    actor_id = uuid4()
    claim = SimpleNamespace(
        id=claim_id,
        parcel_id=parcel_id,
        loss_date=date(2025, 1, 15),
        claim_date=date(2025, 1, 20),
        claimed_area_ha=3.5,
        claimed_loss_pct=80.0,
    )
    parcel = SimpleNamespace(id=parcel_id, area_ha=4.0, geom="parcel-geometry")
    observations = [
        SimpleNamespace(
            id=uuid4(),
            window_start=date(2024, 12, 1),
            window_end=date(2024, 12, 31),
            mean_ndvi=0.7,
            valid_pixel_pct=90,
            cloud_free_obs_count=3,
        ),
        SimpleNamespace(
            id=uuid4(),
            window_start=date(2025, 2, 1),
            window_end=date(2025, 2, 28),
            mean_ndvi=0.69,
            valid_pixel_pct=92,
            cloud_free_obs_count=3,
        ),
    ]
    db = FakeSession(claim, parcel, observations)

    first_assessment = assess_claim(db, claim_id, actor_id)
    db.results = [observations, []]
    second_assessment = assess_claim(db, claim_id, actor_id)

    assert isinstance(first_assessment, Assessment)
    assert isinstance(second_assessment, Assessment)
    assert first_assessment.id != second_assessment.id
    assert first_assessment.input_hash == second_assessment.input_hash
    assert [type(item) for item in db.added] == [Assessment, AuditEvent, Assessment, AuditEvent]
    assert db.added[0].created_by == db.added[2].created_by == actor_id
    assert db.added[0].config_hash and db.added[0].input_hash
    assert db.added[1].event_type == db.added[3].event_type == "assessment.created"
    assert db.added[1].details["assessment_id"] == str(first_assessment.id)
    assert db.added[3].details["assessment_id"] == str(second_assessment.id)
