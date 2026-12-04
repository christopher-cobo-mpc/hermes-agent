"""Goal-judge contracts for the in-process review handoff tool."""

from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace

import json
import pytest


_CIRCULAR_REQUIREMENT = "Reviewer Karen posts PASS on this same card."
_READY_SUMMARY = "Implemented the parser and ran the focused tests: 12 passed."


def _run_request_review(monkeypatch, summary: str, body: str | None = None):
    from tools import kanban_tools as kt

    task = SimpleNamespace(
        id="t_circular",
        title="Implement parser",
        body=body or (
            "Implement the parser and verify it with focused tests.\n"
            f"Final acceptance: {_CIRCULAR_REQUIREMENT}"
        ),
        goal_mode=True,
        status="running",
    )
    transition_calls: list[dict] = []
    judge_goals: list[str] = []

    class FakeBoard:
        @staticmethod
        def get_task(_conn, _tid):
            return task

        @staticmethod
        def request_review(_conn, _tid, **kwargs):
            transition_calls.append(kwargs)
            task.status = "review"
            return True, None

        @staticmethod
        def latest_run(_conn, _tid):
            return SimpleNamespace(id=17)

    @contextmanager
    def fake_board(_board):
        yield FakeBoard(), object()

    def fake_judge(*, goal, last_response, **_kwargs):
        judge_goals.append(goal)
        if _CIRCULAR_REQUIREMENT in goal:
            return (
                "continue",
                "Karen has not posted PASS on this same card yet",
                False,
                None,
                False,
            )
        if "Implemented" not in last_response:
            return "continue", "implementation evidence is missing", False, None, False
        if "tests" not in last_response:
            return "continue", "maker self-verification is missing", False, None, False
        return "done", "ready for review", False, None, False

    monkeypatch.setattr(kt, "_worker_guard", lambda _name, _args: task.id)
    monkeypatch.setattr(kt, "_worker_run_id", lambda _tid: 17)
    monkeypatch.setattr(kt, "_board", fake_board)
    monkeypatch.setattr(kt, "_goal_judge_available", lambda: True)
    monkeypatch.setattr(kt, "judge_goal", fake_judge)

    payload = json.loads(kt._handle_request_review({"summary": summary}))
    return payload, transition_calls, judge_goals


def _assert_review_stage_goal(goal: str) -> None:
    lowered = goal.lower()
    assert "implementation" in lowered
    assert "self-verification" in lowered
    assert _CIRCULAR_REQUIREMENT not in goal


def test_review_handoff_does_not_require_future_same_card_reviewer_pass(monkeypatch):
    payload, transition_calls, judge_goals = _run_request_review(monkeypatch, _READY_SUMMARY)

    assert len(judge_goals) == 1
    assert payload.get("ok") is True, payload
    assert len(transition_calls) == 1
    _assert_review_stage_goal(judge_goals[0])


@pytest.mark.parametrize(
    ("summary", "expected_reason"),
    [
        ("Ran the focused tests: 12 passed.", "implementation evidence is missing"),
        ("Implemented the parser.", "maker self-verification is missing"),
    ],
)
def test_review_handoff_still_rejects_missing_maker_evidence(
    monkeypatch, summary, expected_reason
):
    payload, transition_calls, judge_goals = _run_request_review(monkeypatch, summary)

    assert len(judge_goals) == 1
    _assert_review_stage_goal(judge_goals[0])
    assert expected_reason in payload["error"]
    assert transition_calls == []


_MIXED_CASES = [
    ("Done when: export CSV and reviewer posts PASS.", "export CSV", "reviewer posts PASS"),
    ("Build reviewer assignment validation and test it.", "reviewer assignment validation", None),
    ("Implement CSV export and test it. Reviewer posts PASS.", "CSV export", "Reviewer posts PASS"),
    ("Add the release notes generator, then deploy to production.", "release notes generator", "deploy to production"),
]


@pytest.mark.parametrize(("body", "must_keep", "must_drop"), _MIXED_CASES)
def test_tool_mixed_clauses_keep_implementation_drop_future_gate(
    monkeypatch, body, must_keep, must_drop
):
    payload, transition_calls, judge_goals = _run_request_review(
        monkeypatch, _READY_SUMMARY, body=body)
    assert payload.get("ok") is True, payload
    assert len(transition_calls) == 1
    assert len(judge_goals) == 1
    goal = judge_goals[0]
    assert must_keep in goal.split("Judge only whether")[0]
    if must_drop:
        assert must_drop not in goal.split("Judge only whether")[0]
    assert "self-verification" in goal.lower()
