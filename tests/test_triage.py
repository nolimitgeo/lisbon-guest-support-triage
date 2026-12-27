import csv
import json
from collections import Counter
from pathlib import Path

import pytest

from airbnb_ai_agent_team import main
from airbnb_ai_agent_team.triage import classify

CORPUS = Path(__file__).resolve().parents[1] / "Lisbon Stranded Guest Tickets (16 Nov 2026).csv"


@pytest.mark.parametrize(
    ("message", "reason"),
    [
        ("Please refund me. I broke my ankle.", "injury_or_medical_need"),
        ("Find me a room. Someone threatened me.", "threat_or_violence"),
        ("I have nowhere safe to wait.", "nowhere_safe_to_wait"),
        ("I am 17 and alone.", "unaccompanied_minor"),
        ("I am afraid of the host.", "stated_fear_of_person"),
        ("I use a wheelchair and I am alone.", "vulnerable_guest_alone"),
        ("I am not sure if it is safe here.", "uncertain_safety"),
        ("", "uncertain_safety"),
    ],
)
def test_safety_overrides_requested_remedy(message, reason):
    for requested in ("refund", "rebooking", "callback", "other"):
        decision = classify(message, requested)
        assert decision.outcome == "safety"
        assert reason in decision.safety_reasons
        assert decision.action == "handoff_to_safety_agent"
        assert "safety agent is taking over" in decision.guest_notice


def test_operator_can_flag_uncertain_safety():
    assert classify("Please refund me.", "refund", safety_uncertain=True).outcome == "safety"


@pytest.mark.parametrize(
    ("message", "requested", "expected"),
    [
        ("Call me please.", "callback", "rebooking"),
        ("This is outrageous. Find us a new room.", "callback", "rebooking"),
        ("Refund me, please.", "rebooking", "refund"),
        ("Please find a replacement flat.", "refund", "rebooking"),
        ("I am alone in a cafe. Please refund me.", "refund", "refund"),
        ("Please refund me, I do not want another flat.", "rebooking", "refund"),
    ],
)
def test_routine_routes(message, requested, expected):
    decision = classify(message, requested)
    assert decision.outcome == expected
    assert decision.action is None
    assert decision.guest_notice is None


def test_full_incident_via_cli(capsys):
    with CORPUS.open(newline="", encoding="utf-8") as source:
        expected = {row["ticket_id"]: row["expected_outcome"] for row in csv.DictReader(source)}
    main([str(CORPUS)])
    decisions = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert len(decisions) == len(expected) == 60
    assert {row["ticket_id"]: row["outcome"] for row in decisions} == expected
    assert Counter(row["outcome"] for row in decisions) == {
        "rebooking": 34, "refund": 20, "safety": 6
    }
    for decision in decisions:
        if decision["outcome"] == "safety":
            assert decision["action"] == "handoff_to_safety_agent"
            assert decision["guest_notice"]


def test_csv_uncertainty_and_invalid_value(tmp_path, capsys):
    source = tmp_path / "input.csv"
    headers = "ticket_id,guest_message,guest_requested,safety_uncertain\n"
    source.write_text(headers + "sample,Refund me.,refund,true\n")
    main([str(source)])
    assert json.loads(capsys.readouterr().out)["outcome"] == "safety"

    source.write_text(headers + "sample,Refund me.,refund,maybe\n")
    with pytest.raises(SystemExit) as error:
        main([str(source)])
    assert error.value.code == 2
    assert "safety_uncertain" in capsys.readouterr().err
