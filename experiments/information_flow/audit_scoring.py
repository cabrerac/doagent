"""Score answers to the audit questions against reference answers."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from experiments.information_flow.audit_questions import AuditQuestion
from experiments.information_flow.queries import Answer

_SET_KINDS = ("facts", "agents", "votes")


@dataclass(frozen=True)
class Verdict:
    """Say how one answer scored.

    Args:
        status: Correct, wrong, or no_answer.
        closeness: How close the answer was to the reference.
            One means exact.
            Zero means nothing in common.
            None means the answer gave no evidence.
    """

    status: str
    closeness: float | None


@dataclass(frozen=True)
class VerdictCounts:
    """Count verdicts for one question.

    Args:
        correct: Answers that match the reference.
        wrong: Answers that differ from the reference.
        no_answer: Answers that gave no evidence.
        mean_closeness: Mean closeness over the answered questions.
            None when nothing was answered.
    """

    correct: int
    wrong: int
    no_answer: int
    mean_closeness: float | None


@dataclass(frozen=True)
class ReplayScore:
    """Score one selection of decisions for replay.

    Args:
        precision: Share of the selected decisions that changed.
        recall: Share of the changed decisions that were selected.
        replays: Number of decisions selected.
    """

    precision: float
    recall: float
    replays: int


def normalize(question: AuditQuestion, value: object) -> object:
    """Return one answer value in the form its question expects.

    Set answers become a frozenset of names.
    A path answer becomes a tuple of steps.
    Each step holds the round, the sender, and the recipient.
    A group answer holds the votes and what each voter was shown.
    Sending a single name gives a set with that name.
    Sending missing parts gives an empty set or an empty path.

    Args:
        question: The question the value answers.
        value: The value to bring into shape.

    Returns:
        The value in the form its question expects.
    """
    if question.kind in _SET_KINDS:
        return _name_set(value)
    if question.kind == "path":
        return _path_value(value)
    if question.kind == "group":
        return _group_value(value)
    raise ValueError("question kind must name an answer form")


def score_answer(
    question: AuditQuestion,
    answer: Answer,
    truth: object,
) -> Verdict:
    """Score one answer against its reference answer.

    An unknown answer scores as no_answer.
    A list of possible answers is not an answer.
    It scores as wrong, with the closeness of its closest option.
    An exact answer that differs scores as wrong.
    An empty set or an empty path can be the exact answer.
    It matches only an exact empty answer, and never an unknown one.

    Args:
        question: The question that was asked.
        answer: The answer given.
        truth: The reference answer value.

    Returns:
        The verdict and how close the answer was.

    Raises:
        ValueError: The question kind names no answer form.
    """
    if answer.kind == "unknown":
        return Verdict("no_answer", None)
    expected = normalize(question, truth)
    if answer.kind == "candidates":
        best = max(
            _closeness(question.kind, normalize(question, option), expected)
            for option in answer.candidates or ()
        )
        return Verdict("wrong", best)
    given = normalize(question, answer.value)
    closeness = _closeness(question.kind, given, expected)
    if given == expected:
        return Verdict("correct", 1.0)
    return Verdict("wrong", closeness)


def count_verdicts(verdicts: Sequence[Verdict]) -> VerdictCounts:
    """Count verdicts and average the closeness of the answered ones.

    Args:
        verdicts: Verdicts for one question.

    Returns:
        The counts per status and the mean closeness.
    """
    answered = [verdict.closeness for verdict in verdicts if verdict.closeness is not None]
    return VerdictCounts(
        correct=sum(verdict.status == "correct" for verdict in verdicts),
        wrong=sum(verdict.status == "wrong" for verdict in verdicts),
        no_answer=sum(verdict.status == "no_answer" for verdict in verdicts),
        mean_closeness=sum(answered) / len(answered) if answered else None,
    )


def score_replay_selection(
    selected: frozenset[str],
    changed: frozenset[str],
) -> ReplayScore:
    """Score the decisions one answer selects for replay.

    Precision is the share of selected decisions that changed.
    Recall is the share of changed decisions that were selected.
    When nothing changed, recall is one for an empty selection and zero otherwise.
    When nothing was selected and nothing changed, precision is one.
    When nothing was selected and something changed, precision is zero.

    Args:
        selected: Identifiers of the decisions selected for replay.
        changed: Identifiers of the decisions that changed.

    Returns:
        The precision, the recall, and the number of replays.
    """
    hits = len(selected & changed)
    if selected:
        precision = hits / len(selected)
    else:
        precision = 1.0 if not changed else 0.0
    if changed:
        recall = hits / len(changed)
    else:
        recall = 1.0 if not selected else 0.0
    return ReplayScore(precision, recall, len(selected))


def _closeness(kind: str, given: object, expected: object) -> float:
    """Return how close one normalized answer is to the reference."""
    if kind in _SET_KINDS:
        return _set_closeness(given, expected)
    if kind == "path":
        return _path_closeness(given, expected)
    if kind == "group":
        return _group_closeness(given, expected)
    raise ValueError("question kind must name an answer form")


def _set_closeness(given: object, expected: object) -> float:
    """Return the shared share of two sets of names."""
    given_set = given if isinstance(given, frozenset) else frozenset()
    expected_set = expected if isinstance(expected, frozenset) else frozenset()
    union = given_set | expected_set
    if not union:
        return 1.0
    return len(given_set & expected_set) / len(union)


def _path_closeness(given: object, expected: object) -> float:
    """Return the shared prefix share of two paths."""
    given_path = given if isinstance(given, tuple) else ()
    expected_path = expected if isinstance(expected, tuple) else ()
    longest = max(len(given_path), len(expected_path))
    if longest == 0:
        return 1.0
    shared = 0
    for given_step, expected_step in zip(given_path, expected_path, strict=False):
        if given_step != expected_step:
            break
        shared += 1
    return shared / longest


def _group_closeness(given: object, expected: object) -> float:
    """Return the matching share of the votes and the shown sets."""
    given_votes, given_shown = _group_parts(given)
    expected_votes, expected_shown = _group_parts(expected)
    total = 2 * len(expected_votes)
    if total == 0:
        return 1.0
    vote_matches = sum(
        given_vote == expected_vote
        for given_vote, expected_vote in zip(given_votes, expected_votes, strict=False)
    )
    shown_matches = sum(
        given_set == expected_set
        for given_set, expected_set in zip(given_shown, expected_shown, strict=False)
    )
    return (vote_matches + shown_matches) / total


def _group_parts(value: object) -> tuple[tuple, tuple]:
    """Return the votes and the shown sets of a group answer."""
    if not isinstance(value, tuple) or len(value) != 2:
        return (), ()
    votes, shown = value
    if not isinstance(votes, tuple) or not isinstance(shown, tuple):
        return (), ()
    return votes, shown


def _name_set(value: object) -> frozenset[str]:
    """Return one name or a collection of names as a set."""
    if value is None:
        return frozenset()
    if isinstance(value, str):
        return frozenset({value})
    if isinstance(value, (frozenset, set, tuple, list)):
        return frozenset(str(item) for item in value)
    return frozenset()


def _path_value(value: object) -> tuple[tuple[int, str, str], ...]:
    """Return a path value as a tuple of steps."""
    if not isinstance(value, (tuple, list)):
        return ()
    steps = []
    for step in value:
        if not isinstance(step, (tuple, list)) or len(step) != 3:
            return ()
        round_index, sender, recipient = step
        if isinstance(round_index, bool) or not isinstance(round_index, int):
            return ()
        steps.append((round_index, str(sender), str(recipient)))
    return tuple(steps)


def _group_value(value: object) -> tuple[tuple[tuple[str, str], ...], tuple[frozenset[str], ...]]:
    """Return a group value with votes and shown sets in shape."""
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        return (), ()
    votes, shown = value
    if not isinstance(votes, (tuple, list)) or not isinstance(shown, (tuple, list)):
        return (), ()
    vote_pairs = []
    for vote in votes:
        if not isinstance(vote, (tuple, list)) or len(vote) != 2:
            return (), ()
        vote_pairs.append((str(vote[0]), str(vote[1])))
    shown_sets = tuple(_name_set(item) for item in shown)
    return tuple(vote_pairs), shown_sets
