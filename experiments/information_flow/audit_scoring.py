"""Score answers to the audit questions against reference answers."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from experiments.information_flow.audit_questions import AuditQuestion
from experiments.information_flow.queries import Answer

_SET_KINDS = ("facts", "agents")
_EXACT_KINDS = (
    "name",
    "acted",
    "votes",
    "order",
    "delivery",
    "reason",
    "why",
    "change",
    "match",
)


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
    A votes answer holds the voter and option pairs.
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
    if question.kind in _EXACT_KINDS:
        return _exact_value(question.kind, value)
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
    if kind in _EXACT_KINDS:
        if given == expected:
            return 1.0
        return 0.0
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


def _exact_value(kind: str, value: object) -> object:
    """Return one exact answer in the form its kind expects."""
    if kind == "name":
        if value is None:
            return ""
        return str(value)
    if kind == "acted":
        return _acted_value(value)
    if kind == "votes":
        return _votes_value(value)
    if kind == "order":
        return _order_value(value)
    if kind == "delivery":
        return _delivery_value(value)
    if kind == "reason":
        return _reason_value(value)
    if kind == "why":
        return _why_value(value)
    if kind == "change":
        return _change_value(value)
    if kind == "match":
        return bool(value)
    return value


def _acted_value(value: object) -> tuple[str, frozenset[str]]:
    """Return an action and the options the agent had."""
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        return "", frozenset()
    action, options = value
    return str(action), _name_set(options)


def _votes_value(value: object) -> tuple[tuple[str, str], ...]:
    """Return voter and option pairs."""
    if not isinstance(value, (tuple, list)):
        return ()
    pairs = []
    for vote in value:
        if not isinstance(vote, (tuple, list)) or len(vote) != 2:
            return ()
        pairs.append((str(vote[0]), str(vote[1])))
    return tuple(pairs)


def _order_value(value: object) -> tuple[str, ...]:
    """Return named events in order."""
    if not isinstance(value, (tuple, list)):
        return ()
    return tuple(str(item) for item in value)


def _delivery_value(value: object) -> tuple[int, str] | tuple[()]:
    """Return the first delivery as a round and sender, or an empty tuple."""
    if value in (None, (), []):
        return ()
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        return ()
    round_index, sender = value
    if isinstance(round_index, bool) or not isinstance(round_index, int):
        return ()
    return (round_index, str(sender))


def _reason_value(value: object) -> tuple[float, ...]:
    """Return one reported reason as a tuple of numbers."""
    if not isinstance(value, (tuple, list)):
        return ()
    numbers = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            return ()
        numbers.append(float(item))
    return tuple(numbers)


def _why_value(value: object) -> tuple[tuple[float, ...], frozenset[str]]:
    """Return the reported reason and the facts the decision used."""
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        return (), frozenset()
    reason, facts = value
    return _reason_value(reason), _name_set(facts)


def _change_value(value: object) -> tuple[tuple[float, ...], tuple[float, ...], bool]:
    """Return the reason before, the reason after, and whether they changed."""
    if not isinstance(value, (tuple, list)) or len(value) != 3:
        return (), (), False
    before, after, changed = value
    return _reason_value(before), _reason_value(after), bool(changed)
