"""Pure goal text builders for Kanban lifecycle judge stages."""

from __future__ import annotations

import re
from typing import Literal


GoalJudgeStage = Literal["completion", "review"]

_LATER_STAGE_PATTERNS = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\breview_requested\b",
        r"\breview requested\b",
        r"\breview execution\b",
        r"\breviewer\b",
        r"\bsame[- ]card review\b",
        r"\bmerge(?:d|s)?\b",
        r"\breleas(?:e|ed|es)\b",
        r"\bdeploy(?:ed|ment|ments|s)?\b",
        r"\bdownstream completion\b",
    )
)
_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+")


def _implementation_scope(body: str) -> str:
    """Remove requirements that can only happen after a review handoff."""
    kept: list[str] = []
    for line in body.splitlines():
        for sentence in _SENTENCE_BOUNDARY.split(line.strip()):
            if sentence and not any(pattern.search(sentence) for pattern in _LATER_STAGE_PATTERNS):
                kept.append(sentence)
    return "\n".join(kept)


def build_kanban_goal_judge_target(
    title: str,
    body: str | None,
    *,
    stage: GoalJudgeStage,
) -> str:
    """Build the acceptance target appropriate to a Kanban lifecycle stage."""
    full_goal = f"{title}\n\n{body or ''}".strip()
    if stage == "completion":
        return full_goal
    if stage != "review":
        raise ValueError(f"unsupported goal judge stage: {stage}")

    implementation_scope = _implementation_scope(body or "")
    task_scope = f"{title}\n\n{implementation_scope}".strip()
    return (
        "Review-readiness goal for the implementation stage:\n\n"
        f"{task_scope}\n\n"
        "Judge only whether the evidence shows the implementation is ready for independent "
        "review and includes the maker's self-verification. Do not require the future "
        "review-requested event, reviewer execution or PASS, merge, release, deployment, or "
        "downstream completion."
    )
