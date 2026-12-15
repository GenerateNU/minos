"""Tests that the synthetic templates in templates/ load for tests and Chief demos.

CI runs these, so a broken template file blocks the pull request.
"""

from pathlib import Path

import pytest

from app.template import Template

TEMPLATES_DIR = Path(__file__).resolve().parents[3] / "templates"
TEMPLATE_FILES = sorted(TEMPLATES_DIR.glob("*.json"))


def test_the_templates_folder_has_at_least_one_template() -> None:
    assert TEMPLATE_FILES, f"no template files found in {TEMPLATES_DIR}"


@pytest.mark.parametrize("path", TEMPLATE_FILES, ids=lambda path: path.name)
def test_every_template_file_loads(path: Path) -> None:
    Template.model_validate_json(path.read_text())


def test_the_chief_demo_template_has_the_expected_shape() -> None:
    template = Template.model_validate_json(
        (TEMPLATES_DIR / "demo-seed-library.json").read_text()
    )

    assert {c.id for c in template.criteria} == {
        "visitor-needs",
        "packet-labels",
        "inventory-count",
        "sorting-plan",
        "shelf-layout",
        "unknown-packets",
        "demo-summary",
    }
    assert [c.id for c in template.criteria if c.scope == "overall"] == ["demo-summary"]
    assert {name: f.total_minutes for name, f in template.formats.items()} == {
        "75": 75,
        "90": 90,
    }
