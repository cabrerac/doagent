"""Build the six recording baselines from one captured run."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import hashlib
import hmac
import json

from experiments.information_flow.audit_questions import AuditQuestion
from experiments.information_flow.queries import Answer
from experiments.information_flow.recording import (
    AgentAction,
    RunCapture,
    ShownObservation,
)

BASELINE_NAMES = (
    "outputs_only",
    "full_trace",
    "typed_actions",
    "typed_sources",
    "signed_receipts",
    "log_position",
)


@dataclass(frozen=True)
class BaselineRecord:
    """Hold one baseline copy of a run.

    Args:
        name: Baseline name.
        agents: Agent identifiers, in order.
        fact_ids: Fact identifiers, in order.
        agent_logs: Per-agent logs for a service-style baseline.
        shared_log: Shared log for the log-position baseline.
        reads: Log-position reads.
        joins: Joins needed to read every agent log.
        payload: Stored bytes of this baseline.
        options: Route names, in order.
    """

    name: str
    agents: tuple[str, ...]
    fact_ids: tuple[str, ...]
    agent_logs: Mapping[str, tuple[Mapping[str, object], ...]]
    shared_log: tuple[Mapping[str, object], ...]
    reads: tuple[Mapping[str, object], ...]
    joins: int
    payload: bytes
    options: tuple[str, ...] = ()


@dataclass(frozen=True)
class AnswerWork:
    """Count the work of answering one question.

    Args:
        logs_opened: Separate logs opened to answer.
        rows_read: Stored rows read to answer.
        joins: Times two agent logs were combined.
    """

    logs_opened: int
    rows_read: int
    joins: int


def build_baselines(capture: RunCapture, receipt_key: bytes) -> dict[str, BaselineRecord]:
    """Build all six baselines from one capture.

    Args:
        capture: Captured run.
        receipt_key: Key used to sign receipts.

    Returns:
        Baseline name to the built record.
    """
    built = {}
    built["outputs_only"] = _outputs_only(capture)
    built["full_trace"] = _full_trace(capture)
    built["typed_actions"] = _typed_events(capture, with_sources=False)
    built["typed_sources"] = _typed_events(capture, with_sources=True)
    built["signed_receipts"] = _signed_receipts(capture, receipt_key)
    built["log_position"] = _log_position(capture)
    return built


def without_observations(record: BaselineRecord) -> BaselineRecord:
    """Return the same baseline with observation evidence removed.

    Args:
        record: Built baseline.

    Returns:
        A copy whose shown lists are gone.
    """
    stripped_logs = {}
    for agent_id, rows in record.agent_logs.items():
        kept = []
        for row in rows:
            kind = row.get("kind")
            if kind in ("observation", "receipt"):
                continue
            copy = dict(row)
            copy.pop("held_fact_ids", None)
            copy.pop("source_fact_ids", None)
            kept.append(copy)
        stripped_logs[agent_id] = tuple(kept)
    shared = []
    for row in record.shared_log:
        if row.get("kind") == "observation":
            continue
        shared.append(row)
    payload = json.dumps(
        {
            "logs": {key: list(value) for key, value in stripped_logs.items()},
            "shared": shared,
            "reads": list(record.reads),
        },
        sort_keys=True,
    ).encode("utf-8")
    return BaselineRecord(
        name=record.name,
        agents=record.agents,
        fact_ids=record.fact_ids,
        agent_logs=stripped_logs,
        shared_log=tuple(shared),
        reads=record.reads,
        joins=record.joins,
        payload=payload,
        options=record.options,
    )


def _outputs_only(capture: RunCapture) -> BaselineRecord:
    """Keep only what each agent sent and voted."""
    logs = {}
    for agent_id in capture.agents:
        rows = []
        for action in capture.actions:
            if action.agent_id != agent_id:
                continue
            rows.append(_action_row(action))
        logs[agent_id] = tuple(rows)
    return _service_record("outputs_only", capture, logs)


def _full_trace(capture: RunCapture) -> BaselineRecord:
    """Keep the input and output of each decision."""
    logs = {}
    for agent_id in capture.agents:
        rows = []
        for observation in capture.observations:
            if observation.agent_id != agent_id:
                continue
            if observation.phase == "done":
                continue
            rows.append(_observation_row(observation))
        for action in capture.actions:
            if action.agent_id != agent_id:
                continue
            rows.append(_action_row(action))
        logs[agent_id] = tuple(rows)
    return _service_record("full_trace", capture, logs)


def _typed_events(capture: RunCapture, with_sources: bool) -> BaselineRecord:
    """Keep one chained event per action, with sources when asked."""
    name = "typed_sources" if with_sources else "typed_actions"
    logs = {}
    for agent_id in capture.agents:
        rows = []
        previous = "0" * 64
        for action in capture.actions:
            if action.agent_id != agent_id:
                continue
            row = _action_row(action)
            row["kind"] = "event"
            if with_sources:
                row["source_fact_ids"] = _facts_before_action(capture, action)
                row["belief"] = list(_belief_before_action(capture, action))
            payload = json.dumps(row, sort_keys=True)
            digest = hashlib.sha256((previous + payload).encode("utf-8")).hexdigest()
            row["previous_hash"] = previous
            row["event_hash"] = digest
            previous = digest
            rows.append(row)
        logs[agent_id] = tuple(rows)
    return _service_record(name, capture, logs)


def _signed_receipts(capture: RunCapture, receipt_key: bytes) -> BaselineRecord:
    """Keep the ordered shown list of each read, signed and chained."""
    logs = {}
    for agent_id in capture.agents:
        rows = []
        previous = "0" * 64
        for observation in capture.observations:
            if observation.agent_id != agent_id:
                continue
            if observation.phase == "done":
                continue
            body = {
                "kind": "receipt",
                "agent_id": agent_id,
                "round_index": observation.round_index,
                "phase": observation.phase,
                "held_fact_ids": list(observation.held_fact_ids),
                "audience": list(observation.audience),
                "belief": list(observation.belief),
                "previous_hash": previous,
            }
            payload = json.dumps(body, sort_keys=True).encode("utf-8")
            signature = hmac.new(receipt_key, payload, hashlib.sha256).hexdigest()
            body["signature"] = signature
            previous = signature
            rows.append(body)
        for action in capture.actions:
            if action.agent_id != agent_id:
                continue
            rows.append(_action_row(action))
        logs[agent_id] = tuple(rows)
    return _service_record("signed_receipts", capture, logs)


def _log_position(capture: RunCapture) -> BaselineRecord:
    """Keep one shared log and the position of each read."""
    shared = []
    reads = []
    for observation in capture.observations:
        shared.append(_observation_row(observation))
        if observation.phase == "done":
            continue
        reads.append(
            {
                "agent_id": observation.agent_id,
                "round_index": observation.round_index,
                "phase": observation.phase,
                "position": len(shared),
            }
        )
    for action in capture.actions:
        shared.append(_action_row(action))
    payload = json.dumps(
        {"shared": shared, "reads": reads},
        sort_keys=True,
    ).encode("utf-8")
    return BaselineRecord(
        name="log_position",
        agents=capture.agents,
        fact_ids=capture.fact_ids,
        agent_logs={},
        shared_log=tuple(shared),
        reads=tuple(reads),
        joins=0,
        payload=payload,
        options=capture.options,
    )


def _service_record(
    name: str,
    capture: RunCapture,
    logs: Mapping[str, tuple[Mapping[str, object], ...]],
) -> BaselineRecord:
    """Store one service-style baseline and count its joins."""
    payload = json.dumps(logs, sort_keys=True).encode("utf-8")
    joins = 0
    if len(capture.agents) > 1:
        joins = len(capture.agents) - 1
    return BaselineRecord(
        name=name,
        agents=capture.agents,
        fact_ids=capture.fact_ids,
        agent_logs=logs,
        shared_log=(),
        reads=(),
        joins=joins,
        payload=payload,
        options=capture.options,
    )


def _belief_before_action(capture: RunCapture, action: AgentAction) -> tuple[float, ...]:
    """Return the chances held when one action was chosen."""
    chosen: tuple[float, ...] = ()
    for observation in capture.observations:
        if observation.agent_id != action.agent_id:
            continue
        if observation.phase == "done":
            continue
        if action.kind == "vote" and observation.phase == "vote":
            chosen = observation.belief
        if action.kind == "disclose" and observation.phase == "disclose":
            if observation.round_index == action.round_index - 1:
                chosen = observation.belief
    return chosen


def _facts_before_action(capture: RunCapture, action: AgentAction) -> list[str]:
    """Return the facts held when one action was chosen."""
    chosen: tuple[str, ...] = ()
    for observation in capture.observations:
        if observation.agent_id != action.agent_id:
            continue
        if observation.phase == "done":
            continue
        if action.kind == "vote" and observation.phase == "vote":
            chosen = observation.held_fact_ids
        if action.kind == "disclose" and observation.phase == "disclose":
            if observation.round_index == action.round_index - 1:
                chosen = observation.held_fact_ids
    return list(chosen)


def _action_row(action: AgentAction) -> dict[str, object]:
    """Store one action as a plain mapping."""
    return {
        "kind": "action",
        "agent_id": action.agent_id,
        "round_index": action.round_index,
        "action_kind": action.kind,
        "fact_id": action.fact_id,
        "recipients": list(action.recipients),
        "option": action.option,
    }


def _observation_row(observation: ShownObservation) -> dict[str, object]:
    """Store one observation as a plain mapping."""
    return {
        "kind": "observation",
        "agent_id": observation.agent_id,
        "round_index": observation.round_index,
        "phase": observation.phase,
        "held_fact_ids": list(observation.held_fact_ids),
        "received_fact_ids": list(observation.received_fact_ids),
        "audience": list(observation.audience),
        "belief": list(observation.belief),
    }


@dataclass(frozen=True)
class AnsweredQuestion:
    """Hold one answer and the work used to get it.

    Args:
        answer: Exact answer, or unknown when the evidence is missing.
        work: Logs opened, rows read, and joins used.
    """

    answer: Answer
    work: AnswerWork


def answer_question(
    record: BaselineRecord,
    question: AuditQuestion,
    agent_id: str | None = None,
    fact_id: str | None = None,
    round_index: int | None = None,
    sender_id: str | None = None,
) -> Answer:
    """Answer one audit question from one baseline.

    Args:
        record: Built baseline.
        question: Question to answer.
        agent_id: Agent named by the question, when it needs one.
        fact_id: Fact named by the question, when it needs one.
        round_index: Round named by the question, when it needs one.
        sender_id: Sender named by the question, when it needs one.

    Returns:
        An exact answer, or unknown when the evidence is missing.
    """
    answered = answer_recording(
        record,
        question,
        agent_id,
        fact_id,
        round_index,
        sender_id,
    )
    return answered.answer


def answer_work(
    record: BaselineRecord,
    question: AuditQuestion,
    agent_id: str | None = None,
    fact_id: str | None = None,
    round_index: int | None = None,
    sender_id: str | None = None,
) -> AnswerWork:
    """Count the logs, rows, and joins used to answer one question.

    Args:
        record: Built baseline.
        question: Question to answer.
        agent_id: Agent named by the question, when it needs one.
        fact_id: Fact named by the question, when it needs one.
        round_index: Round named by the question, when it needs one.
        sender_id: Sender named by the question, when it needs one.

    Returns:
        The work of answering that question from this baseline.
    """
    answered = answer_recording(
        record,
        question,
        agent_id,
        fact_id,
        round_index,
        sender_id,
    )
    return answered.work


def answer_recording(
    record: BaselineRecord,
    question: AuditQuestion,
    agent_id: str | None = None,
    fact_id: str | None = None,
    round_index: int | None = None,
    sender_id: str | None = None,
) -> AnsweredQuestion:
    """Answer one question and count the records that answer read.

    Args:
        record: Built baseline.
        question: Question to answer.
        agent_id: Agent named by the question, when it needs one.
        fact_id: Fact named by the question, when it needs one.
        round_index: Round named by the question, when it needs one.
        sender_id: Sender named by the question, when it needs one.

    Returns:
        The answer and the work of reading the needed records.
    """
    reader = _Reader(record)
    answer = reader.answer(
        question,
        agent_id,
        fact_id,
        round_index,
        sender_id,
    )
    return AnsweredQuestion(answer, reader.work())


class _Reader:
    """Read only the stored records one question needs."""

    def __init__(self, record: BaselineRecord) -> None:
        """Start a reader for one baseline.

        Args:
            record: Built baseline.
        """
        self.record = record
        self.opened_agents: list[str] = []
        self.opened_shared = False
        self.rows_read = 0
        self.agent_rows: dict[str, tuple[Mapping[str, object], ...]] = {}

    def work(self) -> AnswerWork:
        """Return the logs, rows, and joins used by this reader.

        Returns:
            The work counted while answering.
        """
        logs_opened = len(self.opened_agents)
        if self.opened_shared:
            logs_opened = 1
        joins = 0
        if len(self.opened_agents) > 1:
            joins = len(self.opened_agents) - 1
        return AnswerWork(logs_opened, self.rows_read, joins)

    def answer(
        self,
        question: AuditQuestion,
        agent_id: str | None,
        fact_id: str | None,
        round_index: int | None,
        sender_id: str | None,
    ) -> Answer:
        """Answer one question from the needed records.

        Args:
            question: Question to answer.
            agent_id: Agent named by the question, when it needs one.
            fact_id: Fact named by the question, when it needs one.
            round_index: Round named by the question, when it needs one.
            sender_id: Sender named by the question, when it needs one.

        Returns:
            An exact answer, or unknown when the evidence is missing.
        """
        outputs_only = self.record.name in ("outputs_only", "typed_actions")
        if question.question_id == "sent":
            return self._sent(fact_id)
        if question.question_id == "received":
            return self._received(fact_id)
        if question.question_id == "acted":
            return self._acted(agent_id, round_index, outputs_only)
        if question.question_id == "group_decision":
            return self._group_votes()
        if question.question_id == "event_order":
            return self._event_order()
        if question.question_id == "first_delivery":
            return self._first_delivery(fact_id, agent_id)
        if outputs_only:
            return Answer("unknown")
        if question.question_id == "looking_at":
            return self._looking_at(agent_id, round_index)
        if question.question_id == "shown_before":
            return self._shown_before_vote(fact_id)
        if question.question_id == "earlier_records":
            return self._looking_at(agent_id, round_index)
        if question.question_id == "fact_path":
            return self._fact_path(fact_id, agent_id)
        if question.question_id == "outcome_chain":
            return self._event_order()
        if question.question_id == "reported_reason":
            return self._reported_reason(agent_id, round_index)
        if question.question_id == "why_decision":
            return self._why_decision(agent_id, round_index)
        if question.question_id == "reason_change":
            return self._reason_change(agent_id, fact_id)
        if question.question_id == "reason_match":
            return self._reason_match(agent_id, round_index)
        return Answer("unknown")

    def _sent(self, fact_id: str | None) -> Answer:
        """Return the agent who first sent one fact."""
        if fact_id is None:
            return Answer("unknown")
        sender = ""
        found = False
        for agent_id in self.record.agents:
            actions = self._agent_actions(agent_id)
            if actions is None or not actions:
                return Answer("unknown")
            for action in actions:
                if action.kind == "disclose" and action.fact_id == fact_id:
                    if not found:
                        sender = agent_id
                        found = True
        if not self.record.agents:
            return Answer("unknown")
        return Answer("exact", sender)

    def _received(self, fact_id: str | None) -> Answer:
        """Return the agents who received one fact after the deal."""
        if fact_id is None:
            return Answer("unknown")
        receivers = []
        for agent_id in self.record.agents:
            actions = self._agent_actions(agent_id)
            if actions is None or not actions:
                return Answer("unknown")
            for action in actions:
                if action.kind != "disclose" or action.fact_id != fact_id:
                    continue
                for recipient_id in action.recipients:
                    if recipient_id not in receivers:
                        receivers.append(recipient_id)
        return Answer("exact", frozenset(receivers))

    def _acted(
        self,
        agent_id: str | None,
        round_index: int | None,
        outputs_only: bool,
    ) -> Answer:
        """Return one action and the options the agent had."""
        if agent_id is None or round_index is None:
            return Answer("unknown")
        actions = self._agent_actions(agent_id)
        if actions is None:
            return Answer("unknown")
        chosen = None
        for action in actions:
            if action.round_index == round_index:
                chosen = action
                break
        if chosen is None:
            return Answer("unknown")
        if chosen.kind == "vote":
            if not self.record.options:
                return Answer("unknown")
            action_text = f"vote:{chosen.option}"
            return Answer("exact", (action_text, frozenset(self.record.options)))
        if outputs_only:
            return Answer("unknown")
        held = self._shown_at(agent_id, round_index - 1)
        if held is None:
            return Answer("unknown")
        fact_id = chosen.fact_id if chosen.fact_id is not None else "none"
        return Answer("exact", (f"disclose:{fact_id}", frozenset(held)))

    def _group_votes(self) -> Answer:
        """Return the votes that produced the group decision."""
        vote_pairs = []
        for agent_id in self.record.agents:
            actions = self._agent_actions(agent_id)
            if actions is None or not actions:
                return Answer("unknown")
            option = self._vote_option(agent_id)
            if option is None:
                continue
            vote_pairs.append((agent_id, option))
        if not vote_pairs:
            return Answer("unknown")
        return Answer("exact", tuple(vote_pairs))

    def _event_order(self) -> Answer:
        """Return the named sends, votes, and outcome in time order."""
        events = []
        actions = []
        for agent_id in self.record.agents:
            agent_actions = self._agent_actions(agent_id)
            if agent_actions is None or not agent_actions:
                return Answer("unknown")
            actions.extend(agent_actions)
        actions.sort(key=lambda action: (action.round_index, action.agent_id))
        votes = []
        for action in actions:
            if action.kind == "disclose" and action.fact_id:
                events.append(
                    f"send:{action.round_index - 1}:{action.agent_id}:{action.fact_id}"
                )
            if action.kind == "vote" and action.option:
                votes.append(action)
        for action in votes:
            events.append(f"vote:{action.agent_id}:{action.option}")
        if not votes or not self.record.options:
            return Answer("unknown")
        counts = {}
        for action in votes:
            option = action.option or ""
            counts[option] = counts.get(option, 0) + 1
        winner = self.record.options[0]
        best = -1
        for option in self.record.options:
            total = counts.get(option, 0)
            if total > best:
                best = total
                winner = option
        events.append(f"outcome:{winner}")
        return Answer("exact", tuple(events))

    def _first_delivery(self, fact_id: str | None, agent_id: str | None) -> Answer:
        """Return the first delivery of one fact to one agent."""
        if fact_id is None or agent_id is None:
            return Answer("unknown")
        if self._missing_agent_log() or self._missing_opening():
            return Answer("unknown")
        delivery = self._delivery(fact_id, agent_id)
        if delivery is None:
            return Answer("exact", ())
        sender_id, disclosure_round = delivery
        return Answer("exact", (disclosure_round, sender_id))

    def _looking_at(self, agent_id: str | None, round_index: int | None) -> Answer:
        """Return the facts one agent was looking at."""
        if agent_id is None or round_index is None:
            return Answer("unknown")
        held = self._shown_at(agent_id, round_index)
        if held is None and round_index > 0:
            held = self._vote_shown(agent_id)
        if held is None:
            return Answer("unknown")
        return Answer("exact", frozenset(held))

    def _reported_reason(self, agent_id: str | None, round_index: int | None) -> Answer:
        """Return the chances one agent reported at one round."""
        if agent_id is None or round_index is None:
            return Answer("unknown")
        belief = self._belief_at(agent_id, round_index)
        if belief is None:
            return Answer("unknown")
        return Answer("exact", belief)

    def _why_decision(self, agent_id: str | None, round_index: int | None) -> Answer:
        """Return the reported reason and the facts the decision used."""
        if agent_id is None or round_index is None:
            return Answer("unknown")
        belief = self._belief_at(agent_id, round_index)
        held = self._shown_at(agent_id, round_index)
        if held is None:
            held = self._vote_shown(agent_id)
        if belief is None or held is None:
            return Answer("unknown")
        return Answer("exact", (belief, frozenset(held)))

    def _reason_change(self, agent_id: str | None, fact_id: str | None) -> Answer:
        """Return the reason before and after one fact arrived."""
        if agent_id is None or fact_id is None:
            return Answer("unknown")
        if self._missing_agent_log() or self._missing_opening():
            return Answer("unknown")
        delivery = self._delivery(fact_id, agent_id)
        if delivery is None:
            first_round = self._first_round(agent_id)
            if first_round is None:
                return Answer("unknown")
            before = self._belief_at(agent_id, first_round)
            if before is None:
                return Answer("unknown")
            return Answer("exact", (before, before, False))
        _sender_id, disclosure_round = delivery
        before = self._belief_at(agent_id, disclosure_round)
        after = self._belief_at(agent_id, disclosure_round + 1)
        if before is None or after is None:
            return Answer("unknown")
        return Answer("exact", (before, after, before != after))

    def _reason_match(self, agent_id: str | None, round_index: int | None) -> Answer:
        """Return whether the vote matched the leading reported chance."""
        if agent_id is None or round_index is None:
            return Answer("unknown")
        option = self._vote_option(agent_id)
        belief = self._belief_at(agent_id, round_index)
        if option is None or belief is None or not self.record.options:
            return Answer("unknown")
        best_index = 0
        best_value = belief[0]
        for index, value in enumerate(belief):
            if value > best_value:
                best_index = index
                best_value = value
        return Answer("exact", option == self.record.options[best_index])

    def _belief_at(self, agent_id: str, round_index: int) -> tuple[float, ...] | None:
        """Return the stored chances of one agent at one round."""
        if self.record.name == "log_position":
            self._open_shared()
            rows = self.record.shared_log
        elif self.record.name == "typed_sources":
            rows = self._open_agent(agent_id)
            for row in rows:
                if row.get("kind") != "event":
                    continue
                action_round = int(row["round_index"])
                if action_round - 1 != round_index and not (
                    row.get("action_kind") == "vote" and round_index == action_round
                ):
                    if action_round - 1 != round_index:
                        continue
                belief = row.get("belief")
                if isinstance(belief, list) and belief:
                    return tuple(float(item) for item in belief)
            return None
        else:
            rows = self._open_agent(agent_id)
        for row in rows:
            if row.get("kind") not in ("observation", "receipt"):
                continue
            if str(row.get("agent_id")) != agent_id:
                continue
            if int(row["round_index"]) != round_index:
                continue
            belief = row.get("belief")
            if not isinstance(belief, list) or not belief:
                return None
            numbers = []
            for item in belief:
                numbers.append(float(item))
            return tuple(numbers)
        return None

    def _shown_facts(self, agent_id: str | None, round_index: int | None) -> Answer:
        """Return the facts shown to one agent at one observation round."""
        if agent_id is None or round_index is None:
            return Answer("unknown")
        held = self._shown_at(agent_id, round_index)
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
        if sent is None:
            return Answer("unknown")
        kept = []
        for fact_id in held:
            if fact_id not in sent:
                kept.append(fact_id)
        return Answer("exact", frozenset(kept))

    def _shown_before_vote(self, fact_id: str | None) -> Answer:
        """Return the agents shown one fact before they voted."""
        if fact_id is None:
            return Answer("unknown")
        agents = []
        for current_id in self.record.agents:
            actions = self._agent_actions(current_id)
            if actions is None or not actions:
                return Answer("unknown")
            if self._vote_option(current_id) is None:
                continue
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
        actions = self._agent_actions(sender_id)
        if actions is None:
            return Answer("unknown")
        for action in actions:
            if action.kind != "disclose":
                continue
            if action.round_index != round_index:
                continue
            return Answer("exact", frozenset(action.recipients))
        return Answer("unknown")

    def _group_decision(self) -> Answer:
        """Return the votes and the facts shown to each voter."""
        vote_pairs = []
        shown_sets = []
        for agent_id in self.record.agents:
            option = self._vote_option(agent_id)
            held = self._vote_shown(agent_id)
            if option is None or held is None:
                return Answer("unknown")
            vote_pairs.append((agent_id, option))
            shown_sets.append(frozenset(held))
        return Answer("exact", (tuple(vote_pairs), tuple(shown_sets)))

    def _fact_path(self, fact_id: str | None, agent_id: str | None) -> Answer:
        """Return the path of one fact to one agent."""
        if fact_id is None or agent_id is None:
            return Answer("unknown")
        if self._missing_agent_log() or self._missing_opening():
            return Answer("unknown")
        path = self._path_to(fact_id, agent_id, set())
        if path is None:
            if self._opening_hand(agent_id) is None:
                return Answer("unknown")
            return Answer("exact", ())
        return Answer("exact", path)

    def _path_to(
        self,
        fact_id: str,
        agent_id: str,
        seen: set[str],
    ) -> tuple[tuple[int, str, str], ...] | None:
        """Follow one fact back to the deal, or return None if it never arrived."""
        if agent_id in seen:
            return None
        seen.add(agent_id)
        opening = self._opening_hand(agent_id)
        if opening is None:
            return None
        if fact_id in opening:
            first_round = self._first_round(agent_id)
            if first_round in (None, 0):
                return ((0, "deal", agent_id),)
            return ((first_round, "join", agent_id),)
        delivery = self._delivery(fact_id, agent_id)
        if delivery is None:
            return None
        sender_id, disclosure_round = delivery
        base = self._path_to(fact_id, sender_id, seen)
        if base is None:
            return None
        step = (disclosure_round, sender_id, agent_id)
        return base + (step,)

    def _shown_at(self, agent_id: str, round_index: int) -> tuple[str, ...] | None:
        """Return the facts shown to one agent at one observation round."""
        if self.record.name == "log_position":
            return self._log_position_shown(agent_id, round_index)
        if self.record.name == "typed_sources":
            return self._typed_source_shown(agent_id, round_index)
        rows = self._open_agent(agent_id)
        for row in rows:
            if row.get("kind") not in ("observation", "receipt"):
                continue
            if int(row["round_index"]) != round_index:
                continue
            held = row.get("held_fact_ids")
            if not isinstance(held, list):
                return None
            facts = []
            for item in held:
                facts.append(str(item))
            return tuple(facts)
        return None

    def _vote_shown(self, agent_id: str) -> tuple[str, ...] | None:
        """Return the facts shown to one agent at the vote."""
        if self.record.name == "typed_sources":
            rows = self._open_agent(agent_id)
            for row in rows:
                if row.get("kind") != "event":
                    continue
                if row.get("action_kind") != "vote":
                    continue
                source = row.get("source_fact_ids")
                if not isinstance(source, list):
                    return None
                facts = []
                for item in source:
                    facts.append(str(item))
                return tuple(facts)
            return None
        if self.record.name == "log_position":
            self._open_shared()
            for read in self.record.reads:
                if str(read["agent_id"]) != agent_id:
                    continue
                if str(read["phase"]) != "vote":
                    continue
                return self._log_position_shown(agent_id, int(read["round_index"]))
            return None
        rows = self._open_agent(agent_id)
        for row in rows:
            if row.get("kind") not in ("observation", "receipt"):
                continue
            if row.get("phase") != "vote":
                continue
            held = row.get("held_fact_ids")
            if not isinstance(held, list):
                return None
            facts = []
            for item in held:
                facts.append(str(item))
            return tuple(facts)
        return None

    def _opening_hand(self, agent_id: str) -> tuple[str, ...] | None:
        """Return the facts one agent held at the deal."""
        if self.record.name == "typed_sources":
            rows = self._open_agent(agent_id)
            for row in rows:
                if row.get("kind") != "event":
                    continue
                source = row.get("source_fact_ids")
                if not isinstance(source, list):
                    return None
                facts = []
                for item in source:
                    facts.append(str(item))
                return tuple(facts)
            return None
        if self.record.name == "log_position":
            first_round = None
            for read in self.record.reads:
                if str(read["agent_id"]) != agent_id:
                    continue
                round_index = int(read["round_index"])
                if first_round is None or round_index < first_round:
                    first_round = round_index
            if first_round is None:
                return None
            return self._log_position_shown(agent_id, first_round)
        first_round = None
        rows = self._open_agent(agent_id)
        for row in rows:
            if row.get("kind") not in ("observation", "receipt"):
                continue
            round_index = int(row["round_index"])
            if first_round is None or round_index < first_round:
                first_round = round_index
        if first_round is None:
            return None
        return self._shown_at(agent_id, first_round)

    def _missing_agent_log(self) -> bool:
        """Return whether any agent log is missing."""
        if self.record.name == "log_position":
            return False
        for agent_id in self.record.agents:
            if not self.record.agent_logs.get(agent_id):
                return True
        return False

    def _missing_opening(self) -> bool:
        """Return whether the opening deal records are missing."""
        if self.record.name != "log_position":
            return False
        for read in self.record.reads:
            if int(read["round_index"]) == 0:
                return False
        return True

    def _first_round(self, agent_id: str) -> int | None:
        """Return the first observation round of one agent."""
        if self.record.name == "log_position":
            first_round = None
            for read in self.record.reads:
                if str(read["agent_id"]) != agent_id:
                    continue
                round_index = int(read["round_index"])
                if first_round is None or round_index < first_round:
                    first_round = round_index
            return first_round
        first_round = None
        rows = self._open_agent(agent_id)
        for row in rows:
            if row.get("kind") not in ("observation", "receipt", "event"):
                continue
            round_index = int(row["round_index"])
            if row.get("kind") == "event":
                round_index = round_index - 1
            if first_round is None or round_index < first_round:
                first_round = round_index
        return first_round

    def _typed_source_shown(self, agent_id: str, round_index: int) -> tuple[str, ...] | None:
        """Return typed-source facts shown at one observation round."""
        rows = self._open_agent(agent_id)
        for row in rows:
            if row.get("kind") != "event":
                continue
            action_round = int(row["round_index"])
            if action_round - 1 != round_index:
                continue
            source = row.get("source_fact_ids")
            if not isinstance(source, list):
                return None
            facts = []
            for item in source:
                facts.append(str(item))
            return tuple(facts)
        return None

    def _log_position_shown(self, agent_id: str, round_index: int) -> tuple[str, ...] | None:
        """Return facts shown to one agent from the shared log and reads."""
        self._open_shared()
        for read in self.record.reads:
            if str(read["agent_id"]) != agent_id:
                continue
            if int(read["round_index"]) != round_index:
                continue
            position = int(read["position"])
            visible = self.record.shared_log[:position]
            for row in visible:
                if row.get("kind") != "observation":
                    continue
                if row.get("agent_id") != agent_id:
                    continue
                if int(row["round_index"]) != round_index:
                    continue
                held = row.get("held_fact_ids")
                if not isinstance(held, list):
                    return None
                facts = []
                for item in held:
                    facts.append(str(item))
                return tuple(facts)
            return None
        return None

    def _sent_facts(self, agent_id: str) -> set[str] | None:
        """Return the facts one agent sent."""
        actions = self._agent_actions(agent_id)
        if actions is None:
            return None
        sent = set()
        for action in actions:
            if action.fact_id:
                sent.add(action.fact_id)
        return sent

    def _vote_option(self, agent_id: str) -> str | None:
        """Return the option one agent voted."""
        actions = self._agent_actions(agent_id)
        if actions is None:
            return None
        for action in actions:
            if action.kind == "vote" and action.option is not None:
                return action.option
        return None

    def _agent_actions(self, agent_id: str) -> tuple[AgentAction, ...] | None:
        """Return the actions stored for one agent."""
        if self.record.name == "log_position":
            self._open_shared()
            actions = []
            for row in self.record.shared_log:
                if row.get("kind") != "action":
                    continue
                if str(row.get("agent_id")) != agent_id:
                    continue
                actions.append(_action_from_row(row))
            return tuple(actions)
        rows = self._open_agent(agent_id)
        actions = []
        for row in rows:
            if row.get("kind") in ("action", "event"):
                actions.append(_action_from_row(row))
        return tuple(actions)

    def _delivery(self, fact_id: str, agent_id: str) -> tuple[str, int] | None:
        """Return the sender and disclosure round that delivered one fact."""
        if self.record.name == "log_position":
            self._open_shared()
            for row in self.record.shared_log:
                if row.get("kind") != "action":
                    continue
                action = _action_from_row(row)
                if action.kind != "disclose" or action.fact_id != fact_id:
                    continue
                if agent_id not in action.recipients:
                    continue
                return action.agent_id, action.round_index - 1
            return None
        for current_id in self.record.agents:
            actions = self._agent_actions(current_id)
            if actions is None:
                continue
            for action in actions:
                if action.kind != "disclose" or action.fact_id != fact_id:
                    continue
                if agent_id not in action.recipients:
                    continue
                return action.agent_id, action.round_index - 1
        return None

    def _open_agent(self, agent_id: str) -> tuple[Mapping[str, object], ...]:
        """Open one agent log and count its rows."""
        cached = self.agent_rows.get(agent_id)
        if cached is not None:
            return cached
        rows = self.record.agent_logs.get(agent_id, ())
        self.agent_rows[agent_id] = rows
        self.opened_agents.append(agent_id)
        self.rows_read += len(rows)
        return rows

    def _open_shared(self) -> None:
        """Open the shared log once and count its rows."""
        if self.opened_shared:
            return
        self.opened_shared = True
        self.rows_read += len(self.record.shared_log) + len(self.record.reads)


def _action_from_row(row: Mapping[str, object]) -> AgentAction:
    """Read one action from a stored mapping."""
    recipients = row.get("recipients") or []
    fact_id = row.get("fact_id")
    option = row.get("option")
    return AgentAction(
        agent_id=str(row["agent_id"]),
        round_index=int(row["round_index"]),
        kind=str(row["action_kind"]),
        fact_id=None if fact_id is None else str(fact_id),
        recipients=tuple(str(item) for item in recipients),
        option=None if option is None else str(option),
    )
