"""Render stored claim evidence as a printable PDF report."""

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

TEMPLATE_DIR = Path(__file__).resolve().parents[1] / "templates"


def render_evidence_pdf(
    claim: dict, parcel: dict, assessment: dict | None, reviews: list[dict], observations: list[dict] | None = None
) -> bytes:
    environment = Environment(
        loader=FileSystemLoader(TEMPLATE_DIR),
        autoescape=select_autoescape(["html", "xml"]),
    )
    html = environment.get_template("evidence_report.html").render(
        claim=claim,
        parcel=parcel,
        assessment=assessment,
        reviews=reviews,
        observations=observations or [],
        disclaimer="Ranking for analyst review; not proof of fraud.",
    )
    from weasyprint import HTML

    return HTML(string=html).write_pdf()
