"""Pure goal text builders for Kanban lifecycle judge stages."""

from __future__ import annotations

import re
from typing import Literal


GoalJudgeStage = Literal["completion", "review"]

# A clause is dropped only when it *asks for a future handoff action* (a reviewer
# doing something, or a merge/release/deploy happening).  A feature that merely
# has one of those words in its name ("reviewer assignment validation") stays.
_LATER_STAGE_PATTERNS = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\breview[_ ]requested\b",
        r"\breview execution\b",
        r"\bsame[- ]card review\b",
        r"\bdownstream completion\b",
        r"\bposts?\s+(?:a\s+)?(?:PASS|FIX)\b",
        r"\breviewers?\b(?:\s+\w+)?\s+"
        r"(?:posts?|passes|approves?|signs?|runs?|executes?|reviews?|gives?|"
        r"confirms?|verdicts?|completes?|merges?)\b",
        r"^\W*(?:(?:then|and|finally|after that)\W+)?(?:merge|release|deploy|ship)\b",
        r"\b(?:is|are|be|been|gets?|after|once|until|before|then)\s+(?:\w+\s+)?"
        r"(?:merged|released|deployed)\b",
    )
)
_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+")
_CLAUSE_BOUNDARY = re.compile(r"\s*(?:;|,|\band\b)\s*", re.IGNORECASE)


def _implementation_scope(body: str) -> str:
    """Drop only the clauses that require a future review/merge/release/deploy handoff."""
    kept: list[str] = []
    for line in body.splitlines():
        for sentence in _SENTENCE_BOUNDARY.split(line.strip()):
            clauses = [c.strip() for c in _CLAUSE_BOUNDARY.split(sentence) if c.strip()]
            if not any(pattern.search(c) for c in clauses for pattern in _LATER_STAGE_PATTERNS):
                if sentence:
                    kept.append(sentence)
                continue
            surviving = [
                c for c in clauses
                if not any(pattern.search(c) for pattern in _LATER_STAGE_PATTERNS)
            ]
            if surviving:
                kept.append(", ".join(surviving).rstrip(".") + ".")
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
