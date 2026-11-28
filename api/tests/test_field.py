import os

import pytest
from pydantic import ValidationError

os.environ.setdefault("DATABASE_URL", "postgresql://unused@localhost/unused")

from app.main import FieldReportIn, task_text  # noqa: E402

BASE = {
    "client_id": "7b1e6a52-3c55-4f3e-9a11-5c2f0b6d0099",
    "event_id": 11,
    "result": "confirmed",
    "position_source": "tower_number",
    "reported_at": "2026-11-28T10:22:00+02:00",
}


def test_task_text_without_explainer():
    text = task_text({"area_m2": 2600, "tower_a": "T-102", "tower_b": "T-103", "explanation_rejected": []})
    assert text.startswith("Satellite shows about 0.26 ha of changed ground between towers T-102 and T-103.")
    assert "Nothing on record explains it." in text


def test_task_text_with_rejected_declaration():
    text = task_text({"area_m2": None, "tower_a": "T-063", "tower_b": "T-064",
                      "explanation_rejected": ["wider_than_declared"]})
    assert "A declaration exists but does not cover it." in text


def test_report_accepts_the_contract_values():
    r = FieldReportIn(**BASE, position_quality={"source": "gnss", "accuracy_m": 4, "osnma": "unknown"})
    assert r.result == "confirmed" and r.position_quality.osnma == "unknown"


@pytest.mark.parametrize("field,value", [
    ("result", "maybe"),
    ("position_source", "wifi"),
    ("client_id", "not-a-uuid"),
    ("lat", 91),
])
def test_report_refuses_values_outside_the_contract(field, value):
    with pytest.raises(ValidationError):
        FieldReportIn(**{**BASE, field: value})


def test_report_refuses_unknown_osnma_state():
    with pytest.raises(ValidationError):
        FieldReportIn(**BASE, position_quality={"osnma": "trusted"})


from app.main import ActionIn  # noqa: E402


@pytest.mark.parametrize("action", ["route", "order_image", "dispatch", "wait_free"])
def test_action_accepts_the_contract_actions(action):
    assert ActionIn(action=action, set_by="planner").action == action


def test_dismissal_needs_a_reason():
    with pytest.raises(ValidationError):
        ActionIn(action="dismiss", set_by="planner")
    with pytest.raises(ValidationError):
        ActionIn(action="dismiss", set_by="planner", reason="   ")
    assert ActionIn(action="dismiss", set_by="planner", reason="Snow on the clearing").action == "dismiss"


@pytest.mark.parametrize("body", [
    {"action": "ignore", "set_by": "planner"},
    {"action": "dispatch", "set_by": ""},
    {"action": "dispatch", "set_by": "   "},
    {"action": "dispatch"},
])
def test_action_needs_a_contract_action_and_a_person(body):
    with pytest.raises(ValidationError):
        ActionIn(**body)


from app.main import ReadinessIn  # noqa: E402


def test_readiness_needs_a_level_a_person_and_a_reason():
    assert ReadinessIn(level="disturbance", set_by="planner", reason="Storm warning").level == "disturbance"
    for body in ({"level": "war", "set_by": "p", "reason": "r"},
                 {"level": "normal", "set_by": " ", "reason": "r"},
                 {"level": "normal", "set_by": "p", "reason": "  "},
                 {"level": "normal", "set_by": "p"}):
        with pytest.raises(ValidationError):
            ReadinessIn(**body)
