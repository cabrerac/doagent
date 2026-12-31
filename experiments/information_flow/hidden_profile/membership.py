"""Play joining and leaving, then answer the core questions."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import json
from pathlib import Path

from experiments.information_flow.audit_questions import audit_question
from experiments.information_flow.audit_scoring import score_answer
from experiments.information_flow.baselines import (
    BASELINE_NAMES,
    BaselineRecord,
    answer_recording,
    build_baselines,
)
from experiments.information_flow.hidden_profile.audit_reference import reference_answers
from experiments.information_flow.hidden_profile.capture import capture_from_records
from experiments.information_flow.hidden_profile.rules import (
    FIVE_AGENT_CONFIG,
    HiddenProfileConfig,
    HiddenProfileEpisode,
    HiddenProfileRules,
)
from experiments.information_flow.hidden_profile.run_doagent import run_session
from experiments.information_flow.hidden_profile.score_baselines import _truth_map
from experiments.information_flow.recording import RunCapture


@dataclass(frozen=True)
class MembershipPlan:
    """Name who leaves, who joins, and when.

    Args:
        leaving_agent: Agent that leaves.
        leave_after_round: Round after which that agent is gone.
        newcomer: Agent that joins.
        join_after_round: Round after which that agent is present.
    """

    leaving_agent: str
    leave_after_round: int
    newcomer: str
    join_after_round: int


DEFAULT_MEMBERSHIP = MembershipPlan(
    leaving_agent="agent-e",
    leave_after_round=1,
    newcomer="agent-f",
    join_after_round=2,
)


@dataclass(frozen=True)
class MembershipScore:
    """Hold one membership score.

    Args:
        name: Baseline name, membership case, or doagent.
        case: log_kept, log_lost, newcomer_full, or newcomer_later.
        correct: Exact answers.
        wrong: Answers that differ from the reference.
        no_answer: Answers with missing evidence.
    """

    name: str
    case: str
    correct: int
    wrong: int
    no_answer: int


def run_membership_episode(
    seed: int,
    config: HiddenProfileConfig = FIVE_AGENT_CONFIG,
    plan: MembershipPlan = DEFAULT_MEMBERSHIP,
    allocation: Mapping[str, Sequence[str]] | None = None,
) -> HiddenProfileEpisode:
    """Run one five-agent episode with a leave and a join.

    Args:
        seed: Deal seed.
        config: Hidden profile configuration.
        plan: Who leaves and who joins.
        allocation: Optional private facts already assigned to each agent.

    Returns:
        The completed episode.
    """
    from experiments.information_flow.hidden_profile.policies import scripted_policy

    rules = HiddenProfileRules(config, plan)
    observations = rules.reset(seed=seed, allocation=allocation, membership=plan)
    policies = {
        agent_id: scripted_policy(agent_id)
        for agent_id in rules.agents
    }
    for _ in range(config.horizon + 1):
        actions = {
            agent_id: policies[agent_id](
                {"inputs": {"observation": observation}}
            )["choice"]["action"]
            for agent_id, observation in observations.items()
        }
        result = rules.step(actions)
        observations = result["observations"]
        if all(result["done"].values()):
            break
    return rules.episode()


def capture_membership_run(
    seed: int,
    output_base: str | Path,
    config: HiddenProfileConfig = FIVE_AGENT_CONFIG,
    plan: MembershipPlan = DEFAULT_MEMBERSHIP,
) -> tuple[RunCapture, dict[str, list[dict[str, object]]], HiddenProfileEpisode]:
    """Play one membership session and return its capture.

    Args:
        seed: Deal seed.
        output_base: Directory for the session files.
        config: Hidden profile configuration.
        plan: Who leaves and who joins.

    Returns:
        The capture, the exported records, and the rules episode.
    """
    run = run_session(
        seed,
        logging_level=1,
        output_base=output_base,
        config=config,
        membership=plan,
    )
    records = json.loads(run.records_path.read_text(encoding="utf-8"))
    roster = tuple(run.rules.agents)
    capture = capture_from_records(records, config, roster)
    return capture, records, run.rules.episode()


def without_agent_log(record: BaselineRecord, agent_id: str) -> BaselineRecord:
    """Return a baseline whose leaving agent took its log away.

    Args:
        record: Built baseline.
        agent_id: Agent that left and removed its log.

    Returns:
        A copy with that agent log removed.
        A shared log keeps the rows, because one store still holds them.
    """
    logs = {}
    for current_id, rows in record.agent_logs.items():
        if current_id == agent_id:
            logs[current_id] = ()
        else:
            logs[current_id] = rows
    return BaselineRecord(
        name=record.name,
        agents=record.agents,
        fact_ids=record.fact_ids,
        agent_logs=logs,
        shared_log=record.shared_log,
        reads=record.reads,
        joins=record.joins,
        payload=record.payload,
        options=record.options,
    )


def limited_reads(
    record: BaselineRecord,
    newcomer: str,
    earliest_round: int,
) -> BaselineRecord:
    """Return a log-position record that hides earlier reads from a newcomer.

    Args:
        record: Log-position baseline.
        newcomer: Agent that joined later.
        earliest_round: First round the newcomer may read.

    Returns:
        A copy whose newcomer reads start at the allowed round.
    """
    kept = []
    for read in record.reads:
        agent_id = str(read["agent_id"])
        if agent_id == newcomer and int(read["round_index"]) < earliest_round:
            continue
        kept.append(read)
    return BaselineRecord(
        name=record.name,
        agents=record.agents,
        fact_ids=record.fact_ids,
        agent_logs=record.agent_logs,
        shared_log=record.shared_log,
        reads=tuple(kept),
        joins=0,
        payload=record.payload,
        options=record.options,
    )


def membership_records(
    capture: RunCapture,
    receipt_key: bytes,
    plan: MembershipPlan = DEFAULT_MEMBERSHIP,
) -> dict[str, BaselineRecord]:
    """Build the membership cases from one capture.

    Args:
        capture: Captured run.
        receipt_key: Key used to sign receipts.
        plan: Who leaves and who joins.

    Returns:
        Named membership cases.
    """
    built = build_baselines(capture, receipt_key)
    cases = {}
    for name, record in built.items():
        cases[f"{name}:log_kept"] = record
        cases[f"{name}:log_lost"] = without_agent_log(record, plan.leaving_agent)
        if name == "log_position":
            cases[f"{name}:newcomer_full"] = record
            cases[f"{name}:newcomer_later"] = limited_reads(
                record,
                plan.newcomer,
                plan.join_after_round,
            )
    return cases


def score_membership(
    seed: int,
    output_base: str,
    config: HiddenProfileConfig = FIVE_AGENT_CONFIG,
    plan: MembershipPlan = DEFAULT_MEMBERSHIP,
) -> tuple[MembershipScore, ...]:
    """Score the six baselines and DOAgent in each membership case.

    Args:
        seed: Deal seed.
        output_base: Directory for the session files.
        config: Hidden profile configuration.
        plan: Who leaves and who joins.

    Returns:
        One score per baseline and case, then the DOAgent score.
    """
    capture, records, episode = capture_membership_run(
        seed,
        output_base,
        config,
        plan,
    )
    reference = reference_answers(episode.events, config)
    voters = tuple(agent_id for agent_id, _option in reference.group_votes)
    vote_round = config.horizon
    truth = _truth_map(reference, vote_round, config)
    asks = _membership_asks(config, voters, vote_round)
    cases = membership_records(capture, b"hidden-profile-receipts", plan)
    scores = []
    for name in BASELINE_NAMES:
        for case in ("log_kept", "log_lost"):
            scores.append(
                _score_record(
                    f"{name}:{case}",
                    case,
                    cases[f"{name}:{case}"],
                    asks,
                    truth,
                )
            )
    scores.append(
        _score_record(
            "log_position:newcomer_full",
            "newcomer_full",
            cases["log_position:newcomer_full"],
            asks,
            truth,
        )
    )
    scores.append(
        _score_record(
            "log_position:newcomer_later",
            "newcomer_later",
            cases["log_position:newcomer_later"],
            asks,
            truth,
        )
    )
    doagent_record = build_baselines(capture, b"doagent-query")["full_trace"]
    scores.append(
        _score_record("doagent", "log_kept", doagent_record, asks, truth)
    )
    del records
    return tuple(scores)


def _membership_asks(
    config: HiddenProfileConfig,
    voters: tuple[str, ...],
    vote_round: int,
) -> tuple[tuple[tuple[object, ...], str, str | None, str | None, int | None], ...]:
    """Return the scored asks for the agents who voted."""
    asks = []
    fact_ids = tuple(fact.fact_id for fact in config.facts)
    for fact_id in fact_ids:
        asks.append((("sent", fact_id), "sent", None, fact_id, None))
        asks.append((("received", fact_id), "received", None, fact_id, None))
        asks.append((("shown_before", fact_id), "shown_before", None, fact_id, None))
        for agent_id in voters:
            asks.append(
                (("first_delivery", fact_id, agent_id), "first_delivery", agent_id, fact_id, None)
            )
            asks.append(
                (("fact_path", fact_id, agent_id), "fact_path", agent_id, fact_id, None)
            )
            asks.append(
                (("reason_change", agent_id, fact_id), "reason_change", agent_id, fact_id, None)
            )
    for agent_id in voters:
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
        asks.append(
            (("acted", agent_id, config.horizon + 1), "acted", agent_id, None, config.horizon + 1)
        )
    asks.append((("group_decision",), "group_decision", None, None, None))
    asks.append((("event_order",), "event_order", None, None, None))
    asks.append((("outcome_chain",), "outcome_chain", None, None, None))
    return tuple(asks)


def _score_record(
    name: str,
    case: str,
    record: BaselineRecord,
    asks: tuple[tuple[tuple[object, ...], str, str | None, str | None, int | None], ...],
    truth: Mapping[tuple[object, ...], object],
) -> MembershipScore:
    """Count correct, wrong, and missing answers for one case."""
    correct = 0
    wrong = 0
    no_answer = 0
    for key, question_id, agent_id, fact_id, round_index in asks:
        if key not in truth:
            continue
        answered = answer_recording(
            record,
            audit_question(question_id),
            agent_id=agent_id,
            fact_id=fact_id,
            round_index=round_index,
        )
        verdict = score_answer(audit_question(question_id), answered.answer, truth[key])
        if verdict.status == "correct":
            correct += 1
        elif verdict.status == "wrong":
            wrong += 1
        else:
            no_answer += 1
    return MembershipScore(name, case, correct, wrong, no_answer)
