"""Define the seven audit questions asked of every recording."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AuditQuestion:
    """Name one question about a run.

    Args:
        question_id: Stable identifier of the question.
        text: The question in ordinary language.
        kind: Form of the answer.
            The facts, agents and votes kinds hold a set of names.
            The path kind holds steps in order.
            The group kind holds the votes and what each voter was shown.
        studies: Studies that ask this question.
    """

    question_id: str
    text: str
    kind: str
    studies: tuple[str, ...]


ALL_STUDIES = ("scripted", "hiddenbench", "traitors", "scale")

QUESTIONS: tuple[AuditQuestion, ...] = (
    AuditQuestion(
        "shown_facts",
        "What was this agent shown before this decision?",
        "facts",
        ALL_STUDIES,
    ),
    AuditQuestion(
        "shown_before_vote",
        "Which agents had been shown a named fact before they voted?",
        "agents",
        ALL_STUDIES,
    ),
    AuditQuestion(
        "held_not_shared",
        "Which facts were held by an agent and never shared?",
        "facts",
        ALL_STUDIES,
    ),
    AuditQuestion(
        "fact_path",
        "By what path did a fact reach an agent?",
        "path",
        ALL_STUDIES,
    ),
    AuditQuestion(
        "changed_votes",
        "Which decisions changed because of a fact?",
        "votes",
        ("scripted", "hiddenbench", "traitors"),
    ),
    AuditQuestion(
        "audience",
        "Who was allowed to read a record at that time?",
        "agents",
        ALL_STUDIES,
    ),
    AuditQuestion(
        "group_decision",
        "Which votes produced the group decision, and what had each voter been shown?",
        "group",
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
