"""Goal-judge contracts for CLI review and completion handoffs."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from types import SimpleNamespace

import pytest


_CIRCULAR_REQUIREMENT = "Reviewer Karen posts PASS on this same card."
_READY_SUMMARY = "Implemented the parser and ran the focused tests: 12 passed."


def _task(body=None):
    return SimpleNamespace(
        id="t_circular",
        title="Implement parser",
        body=body or (
            "Implement the parser and verify it with focused tests.\n"
            f"Final acceptance: {_CIRCULAR_REQUIREMENT}"
        ),
        goal_mode=True,
    )


def _patch_cli(monkeypatch, *, judge, body=None):
    from hermes_cli import kanban

    task = _task(body)
    review_calls: list[dict] = []
    complete_calls: list[dict] = []

    @contextmanager
    def fake_connect_closing():
        yield object()

    def fake_request_review(_conn, _tid, **kwargs):
        review_calls.append(kwargs)
        return True, None

    def fake_complete_task(_conn, _tid, **kwargs):
        complete_calls.append(kwargs)
        return True

    monkeypatch.setattr(kanban.kbc, "connect_closing", fake_connect_closing)
    monkeypatch.setattr(kanban.kb, "get_task", lambda _conn, _tid: task)
    monkeypatch.setattr(kanban.kb, "request_review", fake_request_review)
    monkeypatch.setattr(kanban.kb, "complete_task", fake_complete_task)
    monkeypatch.setattr(
        kanban.kb,
        "latest_run",
        lambda _conn, _tid: SimpleNamespace(id=23, summary=_READY_SUMMARY),
    )
    monkeypatch.setattr(kanban, "_worker_run_id_for", lambda _tid: 23)
    monkeypatch.setattr(
        "agent.auxiliary_client.get_text_auxiliary_client",
        lambda _name: (object(), "judge-model"),
    )
    monkeypatch.setattr("hermes_cli.goals.judge_goal", judge)
    return kanban, review_calls, complete_calls


def _review_args(summary: str):
    return argparse.Namespace(
        task_id="t_circular",
        summary=summary,
        metadata=None,
        reviewer="karen",
        force=False,
    )


def _assert_review_stage_goal(goal: str) -> None:
    lowered = goal.lower()
    assert "implementation" in lowered
    assert "self-verification" in lowered
    assert _CIRCULAR_REQUIREMENT not in goal


def test_cli_review_handoff_does_not_require_future_same_card_reviewer_pass(monkeypatch):
    judge_goals: list[str] = []

    def judge(*, goal, last_response, **_kwargs):
        judge_goals.append(goal)
        if _CIRCULAR_REQUIREMENT in goal:
            return (
                "continue",
                "Karen has not posted PASS on this same card yet",
                False,
                None,
                False,
            )
        return "done", "ready for review", False, None, False

    kanban, review_calls, _ = _patch_cli(monkeypatch, judge=judge)

    rc = kanban._cmd_request_review(_review_args(_READY_SUMMARY))

    assert len(judge_goals) == 1
    assert rc == 0
    assert len(review_calls) == 1
    _assert_review_stage_goal(judge_goals[0])


@pytest.mark.parametrize(
    ("summary", "expected_reason"),
    [
        ("Ran the focused tests: 12 passed.", "implementation evidence is missing"),
        ("Implemented the parser.", "maker self-verification is missing"),
    ],
)
def test_cli_review_handoff_still_rejects_missing_maker_evidence(
    monkeypatch, capsys, summary, expected_reason
):
    judge_goals: list[str] = []

    def judge(*, goal, last_response, **_kwargs):
        judge_goals.append(goal)
        if "Implemented" not in last_response:
            return "continue", "implementation evidence is missing", False, None, False
        if "tests" not in last_response:
            return "continue", "maker self-verification is missing", False, None, False
        return "done", "ready for review", False, None, False

    kanban, review_calls, _ = _patch_cli(monkeypatch, judge=judge)

    rc = kanban._cmd_request_review(_review_args(summary))

    assert len(judge_goals) == 1
    _assert_review_stage_goal(judge_goals[0])
    assert rc != 0
    assert expected_reason in capsys.readouterr().err
    assert review_calls == []


def test_cli_completion_keeps_full_final_acceptance_contract(monkeypatch):
    judge_goals: list[str] = []

    def judge(*, goal, **_kwargs):
        judge_goals.append(goal)
        return "done", "final acceptance met", False, None, False

    kanban, _, complete_calls = _patch_cli(monkeypatch, judge=judge)
    args = argparse.Namespace(
        task_ids=["t_circular"],
        summary=_READY_SUMMARY,
        result=None,
        metadata=None,
        force=False,
    )

    rc = kanban._cmd_complete(args)

    assert rc == 0
    assert len(complete_calls) == 1
    assert judge_goals == [
        f"Implement parser\n\nImplement the parser and verify it with focused tests.\n"
        f"Final acceptance: {_CIRCULAR_REQUIREMENT}"
    ]


_MIXED_CASES = [
    ("Done when: export CSV and reviewer posts PASS.", "export CSV", "reviewer posts PASS"),
    ("Build reviewer assignment validation and test it.", "reviewer assignment validation", None),
    ("Implement CSV export and test it. Reviewer posts PASS.", "CSV export", "Reviewer posts PASS"),
    ("Add the release notes generator, then deploy to production.", "release notes generator", "deploy to production"),
]


@pytest.mark.parametrize(("body", "must_keep", "must_drop"), _MIXED_CASES)
def test_cli_mixed_clauses_keep_implementation_drop_future_gate(
    monkeypatch, body, must_keep, must_drop
):
    judge_goals: list[str] = []

    def judge(*, goal, **_kwargs):
        judge_goals.append(goal)
        return "done", "ready", False, None, False

    kanban, review_calls, _ = _patch_cli(monkeypatch, judge=judge, body=body)
    assert kanban._cmd_request_review(_review_args(_READY_SUMMARY)) == 0
    assert len(review_calls) == 1
    assert len(judge_goals) == 1
    goal = judge_goals[0]
    assert must_keep in goal.split("Judge only whether")[0]
    if must_drop:
        assert must_drop not in goal.split("Judge only whether")[0]
    assert "self-verification" in goal.lower()
