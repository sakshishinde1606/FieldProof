from types import SimpleNamespace

from app.services.evidence_report import render_evidence_pdf


def test_report_renders_assessment_and_review_content_as_pdf(monkeypatch):
    captured = {}

    class FakeHtml:
        def __init__(self, *, string):
            captured["html"] = string

        def write_pdf(self):
            return b"%PDF synthetic fixture"

    monkeypatch.setitem(__import__("sys").modules, "weasyprint", SimpleNamespace(HTML=FakeHtml))
    pdf = render_evidence_pdf(
        {
            "policy_ref": "SYNTH-C-0001",
            "id": "c1",
            "loss_date": "2025-01-01",
            "claim_date": "2025-01-03",
            "claimed_area_ha": 2,
            "claimed_loss_pct": 80,
        },
        {"parcel_ref": "SYNTH-P-001", "district": "Ludhiana", "area_ha": 2, "crop": "wheat", "season": "rabi"},
        {
            "score": 77,
            "risk_band": "critical",
            "confidence": 80,
            "scoring_version": "v1",
            "model_version": "if-2025",
            "cohort_percentile": 5,
            "component_scores": {},
            "input_hash": "a",
            "config_hash": "b",
            "flags": [],
        },
        [{"created_at": "2025-01-04", "decision": "field_visit_required", "notes": "Check parcel"}],
        [
            {
                "window_start": "2024-12-18",
                "window_end": "2025-01-17",
                "source": "sentinel2_pilot",
                "mean_ndvi": 0.14,
                "valid_pixel_pct": 100,
                "cloud_free_obs_count": 3,
                "coverage_metadata": {
                    "collection": "COPERNICUS/S2_SR_HARMONIZED",
                    "scene_cloud_filter": "CLOUDY_PIXEL_PERCENTAGE < 80",
                    "pixel_cloud_mask": "SCL classes 3, 8, 9, 10, 11 masked",
                    "median_ndvi": 0.13,
                },
            }
        ],
    )
    assert pdf.startswith(b"%PDF")
    assert "not proof of fraud" in captured["html"]
    assert "recorded fixture data, not live Sentinel-2" in captured["html"]
    assert "field_visit_required" in captured["html"]
    assert "Isolation Forest: top 95% most anomalous in cohort" in captured["html"]
    assert "Recorded Sentinel-2 pilot" in captured["html"]
    assert "COPERNICUS/S2_SR_HARMONIZED" in captured["html"]
