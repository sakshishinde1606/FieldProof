"""Checks for Alembic migration metadata."""

import ast
from pathlib import Path


def test_alembic_revision_ids_fit_version_column_limit():
    versions_dir = Path(__file__).parents[1] / "app" / "versions"
    revisions = []
    for path in versions_dir.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == "revision" for target in node.targets
            ):
                revisions.append((path.name, ast.literal_eval(node.value)))

    assert revisions
    too_long = [(filename, revision) for filename, revision in revisions if len(revision) > 32]
    assert not too_long, f"Alembic revision IDs exceed alembic_version.version_num VARCHAR(32): {too_long}"
