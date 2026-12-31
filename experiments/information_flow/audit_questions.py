"""Define the fifteen core audit questions asked of every recording."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AuditQuestion:
    """Name one question about a run.

    Args:
        question_id: Stable identifier of the question.
        text: The question in ordinary language.
        kind: Form of the answer.
        dimension: Accountability, traceability, or explainability.
        question_type: Record or link.
        studies: Studies that ask this question.
    """

    question_id: str
    text: str
    kind: str
    dimension: str
    question_type: str
    studies: tuple[str, ...]


ALL_STUDIES = ("scripted", "hiddenbench", "traitors")

QUESTIONS: tuple[AuditQuestion, ...] = (
    AuditQuestion(
        "sent",
        "Who sent this named information?",
        "name",
        "accountability",
        "record",
        ALL_STUDIES,
    ),
    AuditQuestion(
        "received",
        "Who received this named information?",
        "agents",
        "accountability",
        "record",
        ALL_STUDIES,
    ),
    AuditQuestion(
        "acted",
        "What did this agent do at this step, and which options did they have?",
        "acted",
        "accountability",
        "record",
        ALL_STUDIES,
    ),
    AuditQuestion(
        "group_decision",
        "Which agents produced the group decision, and what did each one vote?",
        "votes",
        "accountability",
        "link",
        ALL_STUDIES,
    ),
    AuditQuestion(
        "event_order",
        "In what order did these named events happen?",
        "order",
        "traceability",
        "record",
        ALL_STUDIES,
    ),
    AuditQuestion(
        "first_delivery",
        "Which message first delivered this named information to this named agent?",
        "delivery",
        "traceability",
        "record",
        ALL_STUDIES,
    ),
    AuditQuestion(
        "looking_at",
        "What was this agent looking at when they made this named decision?",
        "facts",
        "traceability",
        "link",
        ALL_STUDIES,
    ),
    AuditQuestion(
        "shown_before",
        "Which agents had been shown this named information before they made this named decision?",
        "agents",
        "traceability",
        "link",
        ALL_STUDIES,
    ),
    AuditQuestion(
        "earlier_records",
        "Which earlier records does this named decision point at?",
        "facts",
        "traceability",
        "link",
        ALL_STUDIES,
    ),
    AuditQuestion(
        "fact_path",
        "What path did this named information take from its source to this named agent?",
        "path",
        "traceability",
        "link",
        ALL_STUDIES,
    ),
    AuditQuestion(
        "outcome_chain",
        "What chain of events produced this named outcome?",
        "order",
        "traceability",
        "link",
        ALL_STUDIES,
    ),
    AuditQuestion(
        "reported_reason",
        "What reason did this agent report for this named decision?",
        "reason",
        "explainability",
        "record",
        ALL_STUDIES,
    ),
    AuditQuestion(
        "why_decision",
        "Why did this agent make this named decision?",
        "why",
        "explainability",
        "link",
        ALL_STUDIES,
    ),
    AuditQuestion(
        "reason_change",
        "How did the reported reason change after this named information?",
        "change",
        "explainability",
        "link",
        ALL_STUDIES,
    ),
    AuditQuestion(
        "reason_match",
        "Did this named decision match the reason the agent reported?",
        "match",
        "explainability",
        "link",
        ALL_STUDIES,
    ),
)


def audit_question(question_id: str) -> AuditQuestion:
    """Return one question by identifier.

    Args:
        question_id: Identifier of the question.

    Returns:
        The named question.

    Raises:
        ValueError: The identifier names no question.
    """
    for question in QUESTIONS:
        if question.question_id == question_id:
            return question
    raise ValueError("question_id must name an audit question")
