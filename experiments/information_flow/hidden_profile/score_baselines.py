"""Score the recording baselines on one scripted Hidden Profile deal."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import json
import time

from doagent.records import shown_ids
from experiments.information_flow.audit_questions import QUESTIONS, audit_question
from experiments.information_flow.audit_scoring import VerdictCounts, count_verdicts, score_answer
from experiments.information_flow.baselines import (
    BASELINE_NAMES,
    AnswerWork,
    BaselineRecord,
    answer_recording,
    build_baselines,
)
from experiments.information_flow.hidden_profile.audit_reference import (
    DealReference,
    reference_answers,
)
from experiments.information_flow.hidden_profile.capture import capture_run
from experiments.information_flow.hidden_profile.deals import list_deals
from experiments.information_flow.hidden_profile.rules import (
    DEFAULT_CONFIG,
    HiddenProfileConfig,
    run_episode,
)
from experiments.information_flow.hidden_profile.sample_deals import draw_seeds
from experiments.information_flow.queries import Answer
from experiments.information_flow.recording import (
    AgentAction,
    RunCapture,
    ShownObservation,
    opening_hands,
)


@dataclass(frozen=True)
class BaselineScore:
    """Hold the score of one baseline on one deal.

    Args:
        name: Baseline name, or doagent.
        correct: Exact answers.
        wrong: Answers that differ from the reference.
        no_answer: Answers with missing evidence.
        ties: Questions where this baseline matches DOAgent.
        stored_bytes: Bytes stored by the baseline.
        record_seconds: Time taken to capture and build.
        read_seconds: Time taken to answer the questions.
        joins: Joins counted for a service-style baseline.
        logs_opened: Logs opened while answering the deal.
        rows_read: Rows read while answering the deal.
        answer_joins: Joins used while answering the deal.
        question_scores: Correct, wrong, missing, and closeness for each question.
    """

    name: str
    correct: int
    wrong: int
    no_answer: int
    ties: int
    stored_bytes: int
    record_seconds: float
    read_seconds: float
    joins: int
    logs_opened: int
    rows_read: int
    answer_joins: int
    question_scores: Mapping[str, VerdictCounts]


def score_deal(
    seed: int,
    output_base: str,
    config: HiddenProfileConfig = DEFAULT_CONFIG,
    allocation: Mapping[str, Sequence[str]] | None = None,
) -> tuple[BaselineScore, ...]:
    """Score the six baselines and DOAgent on one deal.

    Args:
        seed: Deal seed.
        output_base: Directory for the session files.
        config: Hidden profile configuration.
        allocation: Optional private facts already assigned to each agent.

    Returns:
        One score per baseline, then the DOAgent score.
    """
    started = time.perf_counter()
    capture, records = capture_run(seed, output_base, config, allocation)
    capture_seconds = time.perf_counter() - started
    episode = run_episode(seed, config, allocation)
    reference = reference_answers(episode.events, config)
    built_started = time.perf_counter()
    built = build_baselines(capture, b"hidden-profile-receipts")
    build_seconds = time.perf_counter() - built_started
    vote_round = config.horizon
    doagent_started = time.perf_counter()
    doagent_answers, doagent_work = _ask_doagent(
        records,
        config,
        reference,
        vote_round,
    )
    doagent_read_seconds = time.perf_counter() - doagent_started
    scores = []
    for name in BASELINE_NAMES:
        record = built[name]
        read_started = time.perf_counter()
        answers, work = _ask_baseline(record, reference, vote_round, config)
        read_seconds = time.perf_counter() - read_started
        scores.append(
            _score_answers(
                name,
                answers,
                doagent_answers,
                reference,
                vote_round,
                config,
                len(record.payload),
                capture_seconds + build_seconds,
                read_seconds,
                record.joins,
                work.logs_opened,
                work.rows_read,
                work.joins,
            )
        )
    scores.append(
        _score_answers(
            "doagent",
            doagent_answers,
            doagent_answers,
            reference,
            vote_round,
            config,
            _records_bytes(records),
            capture_seconds,
            doagent_read_seconds,
            0,
            doagent_work.logs_opened,
            doagent_work.rows_read,
            doagent_work.joins,
        )
    )
    return tuple(scores)


def score_listed(
    output_base: str,
    config: HiddenProfileConfig = DEFAULT_CONFIG,
) -> tuple[tuple[BaselineScore, ...], ...]:
    """Score every listed deal of one configuration.

    Args:
        output_base: Directory for the session files.
        config: Hidden profile configuration.

    Returns:
        Scores for each deal, in listing order.
    """
    listing = list_deals(config)
    reports = []
    for index, allocation in enumerate(listing.allocations):
        reports.append(score_deal(index, output_base, config, dict(allocation)))
    return tuple(reports)


def score_sampled(
    output_base: str,
    config: HiddenProfileConfig,
) -> tuple[tuple[BaselineScore, ...], ...]:
    """Score the fixed sample of one configuration.

    Args:
        output_base: Directory for the session files.
        config: Hidden profile configuration.

    Returns:
        Scores for each sampled deal, in sample order.
    """
    reports = []
    for seed in draw_seeds():
        reports.append(score_deal(seed, output_base, config))
    return tuple(reports)


def _ask_baseline(
    record: BaselineRecord,
    reference: DealReference,
    vote_round: int,
    config: HiddenProfileConfig,
) -> tuple[dict[tuple[object, ...], Answer], AnswerWork]:
    """Ask one baseline every scored question of one deal."""
    answers = {}
    logs_opened = 0
    rows_read = 0
    joins = 0
    for key, question_id, agent_id, fact_id, round_index in _question_asks(
        config,
        vote_round,
    ):
        answered = answer_recording(
            record,
            audit_question(question_id),
            agent_id=agent_id,
            fact_id=fact_id,
            round_index=round_index,
        )
        answers[key] = answered.answer
        logs_opened += answered.work.logs_opened
        rows_read += answered.work.rows_read
        joins += answered.work.joins
    return answers, AnswerWork(logs_opened, rows_read, joins)


def _ask_doagent(
    records: Mapping[str, Sequence[Mapping[str, object]]],
    config: HiddenProfileConfig,
    reference: DealReference,
    vote_round: int,
) -> tuple[dict[tuple[object, ...], Answer], AnswerWork]:
    """Answer the same questions from DOAgent shown records."""
    answers = {}
    logs_opened = 0
    rows_read = 0
    for key, question_id, agent_id, fact_id, round_index in _question_asks(
        config,
        vote_round,
    ):
        answered = _answer_doagent(
            records,
            config,
            question_id,
            agent_id=agent_id,
            fact_id=fact_id,
            round_index=round_index,
        )
        answers[key] = answered[0]
        logs_opened += answered[1].logs_opened
        rows_read += answered[1].rows_read
    return answers, AnswerWork(logs_opened, rows_read, 0)


def _question_asks(
    config: HiddenProfileConfig,
    vote_round: int,
) -> tuple[tuple[tuple[object, ...], str, str | None, str | None, int | None], ...]:
    """Return the scored asks of one deal."""
    asks = []
    fact_ids = tuple(fact.fact_id for fact in config.facts)
    for fact_id in fact_ids:
        asks.append((("sent", fact_id), "sent", None, fact_id, None))
        asks.append((("received", fact_id), "received", None, fact_id, None))
        asks.append((("shown_before", fact_id), "shown_before", None, fact_id, None))
        for agent_id in config.agents:
            asks.append(
                (("first_delivery", fact_id, agent_id), "first_delivery", agent_id, fact_id, None)
            )
            asks.append(
                (("fact_path", fact_id, agent_id), "fact_path", agent_id, fact_id, None)
            )
            asks.append(
                (("reason_change", agent_id, fact_id), "reason_change", agent_id, fact_id, None)
            )
    for agent_id in config.agents:
        asks.append((("looking_at", agent_id, vote_round), "looking_at", agent_id, None, vote_round))
        asks.append(
            (("earlier_records", agent_id, vote_round), "earlier_records", agent_id, None, vote_round)
        )
        asks.append(
            (("reported_reason", agent_id, vote_round), "reported_reason", agent_id, None, vote_round)
        )
        asks.append(
            (("why_decision", agent_id, vote_round), "why_decision", agent_id, None, vote_round)
        )
        asks.append(
            (("reason_match", agent_id, vote_round), "reason_match", agent_id, None, vote_round)
        )
        for round_index in range(1, config.horizon + 1):
            asks.append(
                (("acted", agent_id, round_index), "acted", agent_id, None, round_index)
            )
        asks.append(
            (("acted", agent_id, config.horizon + 1), "acted", agent_id, None, config.horizon + 1)
        )
    asks.append((("group_decision",), "group_decision", None, None, None))
    asks.append((("event_order",), "event_order", None, None, None))
    asks.append((("outcome_chain",), "outcome_chain", None, None, None))
    return tuple(asks)


def _answer_doagent(
    records: Mapping[str, Sequence[Mapping[str, object]]],
    config: HiddenProfileConfig,
    question_id: str,
    agent_id: str | None = None,
    fact_id: str | None = None,
    round_index: int | None = None,
    sender_id: str | None = None,
) -> tuple[Answer, AnswerWork]:
    """Answer one question from the session records."""
    reader = _DoagentReader(records)
    answer = reader.answer(config, question_id, agent_id, fact_id, round_index, sender_id)
    return answer, reader.work()


class _DoagentReader:
    """Read the session store for one question."""

    def __init__(self, records: Mapping[str, Sequence[Mapping[str, object]]]) -> None:
        """Start a reader for one session store.

        Args:
            records: Session records grouped by kind.
        """
        self.records = records
        self.rows_read = 0
        self.opened = False

    def work(self) -> AnswerWork:
        """Return the work of reading the session store.

        Returns:
            One store, the rows examined, and no joins.
        """
        logs_opened = 0
        if self.opened:
            logs_opened = 1
        return AnswerWork(logs_opened, self.rows_read, 0)

    def answer(
        self,
        config: HiddenProfileConfig,
        question_id: str,
        agent_id: str | None,
        fact_id: str | None,
        round_index: int | None,
        sender_id: str | None,
    ) -> Answer:
        """Answer one question from the session records."""
        recovered = self._capture_from_records(config)
        if recovered is None:
            return Answer("unknown")
        record = build_baselines(recovered, b"doagent-query")["full_trace"]
        answered = answer_recording(
            record,
            audit_question(question_id),
            agent_id=agent_id,
            fact_id=fact_id,
            round_index=round_index,
            sender_id=sender_id,
        )
        return answered.answer

    def _shown_facts(self, agent_id: str | None) -> Answer:
        """Return the facts shown to one agent at the vote."""
        if agent_id is None:
            return Answer("unknown")
        held = self._vote_shown(agent_id)
        if held is None:
            return Answer("unknown")
        return Answer("exact", frozenset(held))

    def _held_not_shared(self, agent_id: str | None) -> Answer:
        """Return the facts one agent held at the vote and never sent."""
        if agent_id is None:
            return Answer("unknown")
        held = self._vote_shown(agent_id)
        if held is None:
            return Answer("unknown")
        sent = self._sent_facts(agent_id)
        kept = []
        for item in held:
            if item not in sent:
                kept.append(item)
        return Answer("exact", frozenset(kept))

    def _shown_before_vote(
        self,
        config: HiddenProfileConfig,
        fact_id: str | None,
    ) -> Answer:
        """Return the agents shown one fact before they voted."""
        if fact_id is None:
            return Answer("unknown")
        agents = []
        for current_id in config.agents:
            held = self._vote_shown(current_id)
            if held is None:
                return Answer("unknown")
            if fact_id in held:
                agents.append(current_id)
        return Answer("exact", frozenset(agents))

    def _audience(self, round_index: int | None, sender_id: str | None) -> Answer:
        """Return the recipients of one disclosure."""
        if round_index is None or sender_id is None:
            return Answer("unknown")
        return _audience_from_records(self._opened_records(), round_index, sender_id)

    def _group_decision(self, config: HiddenProfileConfig) -> Answer:
        """Return the votes and the facts shown to each voter."""
        vote_pairs = []
        shown_sets = []
        for agent_id in config.agents:
            option = self._vote_option(agent_id)
            held = self._vote_shown(agent_id)
            if option is None or held is None:
                return Answer("unknown")
            vote_pairs.append((agent_id, option))
            shown_sets.append(frozenset(held))
        return Answer("exact", (tuple(vote_pairs), tuple(shown_sets)))

    def _fact_path(
        self,
        config: HiddenProfileConfig,
        fact_id: str | None,
        agent_id: str | None,
    ) -> Answer:
        """Return the path of one fact to one agent."""
        if fact_id is None or agent_id is None:
            return Answer("unknown")
        recovered = self._capture_from_records(config)
        if recovered is None:
            return Answer("unknown")
        path = _path_from_capture(recovered, fact_id, agent_id)
        if path is None:
            return Answer("exact", ())
        return Answer("exact", path)

    def _vote_shown(self, agent_id: str) -> tuple[str, ...] | None:
        """Return the facts shown to one agent at the vote."""
        records = self._opened_records()
        by_id = {}
        for kind in ("observation", "agent_update", "outcome", "trace"):
            for row in records.get(kind) or ():
                self.rows_read += 1
                record_id = row.get("id")
                if isinstance(record_id, str):
                    by_id[record_id] = row
        for row in records.get("agent_update") or ():
            self.rows_read += 1
            if row.get("actor") != agent_id:
                continue
            action = _action_of(row)
            if action is None or action.get("kind") != "vote":
                continue
            ids = shown_ids(row, by_id.get) or []
            held = []
            for record_id in ids:
                item = by_id.get(record_id)
                if not isinstance(item, Mapping) or item.get("kind") != "observation":
                    continue
                payload = item.get("payload")
                if not isinstance(payload, Mapping):
                    continue
                observation = payload.get("observation")
                if not isinstance(observation, Mapping):
                    continue
                held = []
                for fact in observation.get("held_facts") or ():
                    if isinstance(fact, Mapping) and fact.get("fact_id"):
                        held.append(str(fact["fact_id"]))
            return tuple(held)
        return None

    def _sent_facts(self, agent_id: str) -> set[str]:
        """Return the facts one agent sent."""
        sent = set()
        for row in self._opened_records().get("agent_update") or ():
            self.rows_read += 1
            if row.get("actor") != agent_id:
                continue
            action = _action_of(row)
            if action is None:
                continue
            fact_id = action.get("fact_id")
            if fact_id:
                sent.add(str(fact_id))
        return sent

    def _vote_option(self, agent_id: str) -> str | None:
        """Return the option one agent voted."""
        for row in self._opened_records().get("agent_update") or ():
            self.rows_read += 1
            if row.get("actor") != agent_id:
                continue
            action = _action_of(row)
            if action is None or action.get("kind") != "vote":
                continue
            option = action.get("option")
            if option is None:
                return None
            return str(option)
        return None

    def _capture_from_records(self, config: HiddenProfileConfig) -> RunCapture | None:
        """Rebuild observations and actions from the session records."""
        observations = []
        for row in self._opened_records().get("observation") or ():
            self.rows_read += 1
            payload = row.get("payload")
            if not isinstance(payload, Mapping):
                continue
            observation = payload.get("observation")
            if not isinstance(observation, Mapping):
                continue
            held = []
            for item in observation.get("held_facts") or ():
                if isinstance(item, Mapping) and item.get("fact_id"):
                    held.append(str(item["fact_id"]))
            received = []
            for item in observation.get("received") or ():
                if isinstance(item, Mapping) and item.get("fact_id"):
                    received.append(str(item["fact_id"]))
            audience = tuple(str(item) for item in row.get("audience") or ())
            current_id = audience[0] if audience else str(row.get("actor"))
            observations.append(
                ShownObservation(
                    agent_id=current_id,
                    round_index=int(payload["round"]),
                    phase=str(observation.get("phase")),
                    held_fact_ids=tuple(held),
                    received_fact_ids=tuple(received),
                    audience=audience,
                    belief=_belief_tuple(observation.get("belief")),
                )
            )
        actions = []
        for row in self._opened_records().get("agent_update") or ():
            self.rows_read += 1
            payload = row.get("payload")
            if not isinstance(payload, Mapping):
                continue
            decision = payload.get("decision")
            if not isinstance(decision, Mapping):
                continue
            request = decision.get("request")
            response = decision.get("response")
            if not isinstance(request, Mapping) or not isinstance(response, Mapping):
                continue
            context = request.get("context")
            choice = response.get("choice")
            if not isinstance(context, Mapping) or not isinstance(choice, Mapping):
                continue
            action = choice.get("action")
            if not isinstance(action, Mapping):
                continue
            recipients = tuple(str(item) for item in action.get("recipients") or ())
            fact_id = action.get("fact_id")
            option = action.get("option")
            actions.append(
                AgentAction(
                    agent_id=str(row.get("actor")),
                    round_index=int(context["round"]),
                    kind=str(action.get("kind")),
                    fact_id=None if fact_id is None else str(fact_id),
                    recipients=recipients,
                    option=None if option is None else str(option),
                )
            )
        if not observations:
            return None
        fact_ids = []
        for fact in config.facts:
            fact_ids.append(fact.fact_id)
        return RunCapture(
            config.agents,
            tuple(fact_ids),
            tuple(observations),
            tuple(actions),
            config.options,
        )

    def _opened_records(self) -> Mapping[str, Sequence[Mapping[str, object]]]:
        """Open the session store once."""
        self.opened = True
        return self.records


def _path_from_capture(
    capture: RunCapture,
    fact_id: str,
    agent_id: str,
) -> tuple[tuple[int, str, str], ...] | None:
    """Return the path of one fact to one agent, or None if it never arrived."""
    hands = opening_hands(capture)
    paths: dict[tuple[str, str], tuple[tuple[int, str, str], ...]] = {}
    for current_id, held in hands.items():
        for held_id in held:
            paths[(held_id, current_id)] = ((0, "deal", current_id),)
    for action in capture.actions:
        if action.kind != "disclose" or action.fact_id is None:
            continue
        disclosure_round = action.round_index - 1
        for recipient_id in action.recipients:
            key = (action.fact_id, recipient_id)
            if key in paths:
                continue
            base = paths.get((action.fact_id, action.agent_id))
            if base is None:
                base = ((disclosure_round, action.agent_id, action.agent_id),)
            step = (disclosure_round, action.agent_id, recipient_id)
            paths[key] = base + (step,)
    return paths.get((fact_id, agent_id))


def _audience_from_records(
    records: Mapping[str, Sequence[Mapping[str, object]]],
    round_index: int,
    sender_id: str,
) -> Answer:
    """Return the recipients stored on one disclosure."""
    for row in records.get("agent_update") or ():
        if row.get("actor") != sender_id:
            continue
        payload = row.get("payload")
        if not isinstance(payload, Mapping):
            continue
        decision = payload.get("decision")
        if not isinstance(decision, Mapping):
            continue
        request = decision.get("request")
        if not isinstance(request, Mapping):
            continue
        context = request.get("context")
        if not isinstance(context, Mapping):
            continue
        if int(context.get("round", -1)) != round_index:
            continue
        action = _action_of(row)
        if action is None or action.get("kind") != "disclose":
            continue
        recipients = action.get("recipients") or []
        return Answer("exact", frozenset(str(item) for item in recipients))
    return Answer("unknown")


def _action_of(row: Mapping[str, object]) -> Mapping[str, object] | None:
    """Return the action stored on one agent update."""
    payload = row.get("payload")
    if not isinstance(payload, Mapping):
        return None
    decision = payload.get("decision")
    if not isinstance(decision, Mapping):
        return None
    response = decision.get("response")
    if not isinstance(response, Mapping):
        return None
    choice = response.get("choice")
    if not isinstance(choice, Mapping):
        return None
    action = choice.get("action")
    if not isinstance(action, Mapping):
        return None
    return action


def _score_answers(
    name: str,
    answers: Mapping[tuple[object, ...], Answer],
    doagent_answers: Mapping[tuple[object, ...], Answer],
    reference: DealReference,
    vote_round: int,
    config: HiddenProfileConfig,
    stored_bytes: int,
    record_seconds: float,
    read_seconds: float,
    joins: int,
    logs_opened: int,
    rows_read: int,
    answer_joins: int,
) -> BaselineScore:
    """Count correct, wrong, missing, and tied answers."""
    truth = _truth_map(reference, vote_round, config)
    correct = 0
    wrong = 0
    no_answer = 0
    ties = 0
    grouped: dict[str, list] = {question.question_id: [] for question in QUESTIONS}
    for key, expected in truth.items():
        question = audit_question(str(key[0]))
        verdict = score_answer(question, answers[key], expected)
        grouped[question.question_id].append(verdict)
        if verdict.status == "correct":
            correct += 1
        elif verdict.status == "wrong":
            wrong += 1
        else:
            no_answer += 1
        other = doagent_answers.get(key)
        if other is not None and answers[key] == other:
            ties += 1
    question_scores = {
        question_id: count_verdicts(verdicts)
        for question_id, verdicts in grouped.items()
    }
    return BaselineScore(
        name,
        correct,
        wrong,
        no_answer,
        ties,
        stored_bytes,
        record_seconds,
        read_seconds,
        joins,
        logs_opened,
        rows_read,
        answer_joins,
        question_scores,
    )


def _truth_map(
    reference: DealReference,
    vote_round: int,
    config: HiddenProfileConfig,
) -> dict[tuple[object, ...], object]:
    """Return the reference value of every scored question."""
    from experiments.information_flow.hidden_profile.audit_reference import (
        leading_option,
    )

    truth = {}
    agents = tuple(reference.shown_at_vote)
    present = []
    for agent_id, _round_index in reference.shown_at_disclosure:
        if agent_id not in present:
            present.append(agent_id)
    for agent_id in agents:
        if agent_id not in present:
            present.append(agent_id)
    for fact_id in reference.senders:
        truth[("sent", fact_id)] = reference.senders[fact_id]
        truth[("received", fact_id)] = reference.receivers[fact_id]
        truth[("shown_before", fact_id)] = reference.shown_before_vote[fact_id]
        for agent_id in present:
            truth[("first_delivery", fact_id, agent_id)] = reference.first_delivery[
                (fact_id, agent_id)
            ]
            truth[("fact_path", fact_id, agent_id)] = reference.paths.get(
                (fact_id, agent_id),
                (),
            )
            delivery = reference.first_delivery[(fact_id, agent_id)]
            if delivery == ():
                before = _first_belief(reference, agent_id)
                truth[("reason_change", agent_id, fact_id)] = (before, before, False)
            else:
                disclosure_round, _sender = delivery
                before = reference.beliefs[(agent_id, disclosure_round)]
                after = reference.beliefs.get((agent_id, disclosure_round + 1))
                if after is None:
                    after = reference.beliefs.get((agent_id, vote_round))
                if after is None:
                    after = _first_belief(reference, agent_id)
                truth[("reason_change", agent_id, fact_id)] = (
                    before,
                    after,
                    before != after,
                )
    for agent_id in present:
        for round_index in range(config.horizon):
            key = (agent_id, round_index)
            if key not in reference.shown_at_disclosure:
                continue
            held = reference.shown_at_disclosure[key]
            fact_id = "none"
            for item in reference.event_order:
                parts = item.split(":")
                if (
                    parts[0] == "send"
                    and int(parts[1]) == round_index
                    and parts[2] == agent_id
                ):
                    fact_id = parts[3]
            truth[("acted", agent_id, round_index + 1)] = (
                f"disclose:{fact_id}",
                held,
            )
    for agent_id in agents:
        truth[("looking_at", agent_id, vote_round)] = reference.shown_at_vote[agent_id]
        truth[("earlier_records", agent_id, vote_round)] = reference.shown_at_vote[agent_id]
        vote_belief = reference.beliefs[(agent_id, vote_round)]
        truth[("reported_reason", agent_id, vote_round)] = vote_belief
        truth[("why_decision", agent_id, vote_round)] = (
            vote_belief,
            reference.shown_at_vote[agent_id],
        )
        voted = dict(reference.group_votes)[agent_id]
        truth[("reason_match", agent_id, vote_round)] = voted == leading_option(
            vote_belief,
            reference.options,
        )
        truth[("acted", agent_id, config.horizon + 1)] = (
            f"vote:{voted}",
            frozenset(reference.options),
        )
    truth[("group_decision",)] = reference.group_votes
    truth[("event_order",)] = reference.event_order
    truth[("outcome_chain",)] = reference.outcome_chain
    return truth


def _first_belief(reference: DealReference, agent_id: str) -> tuple[float, ...]:
    """Return the first reported reason of one agent."""
    rounds = []
    for current_id, round_index in reference.beliefs:
        if current_id == agent_id:
            rounds.append(round_index)
    if not rounds:
        return ()
    return reference.beliefs[(agent_id, min(rounds))]


def _belief_tuple(value: object) -> tuple[float, ...]:
    """Return stored chances, or an empty tuple when none were stored."""
    if not isinstance(value, (tuple, list)):
        return ()
    numbers = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            return ()
        numbers.append(float(item))
    return tuple(numbers)


def _records_bytes(records: Mapping[str, Sequence[Mapping[str, object]]]) -> int:
    """Count the exported session records as stored bytes."""
    return len(json.dumps(records, sort_keys=True).encode("utf-8"))
