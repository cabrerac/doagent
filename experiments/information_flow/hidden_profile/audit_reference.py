"""Give exact answers to the audit questions for one scripted deal.

The answers come from the rules events.
No recorder is read.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from experiments.information_flow.events import (
    ActionEvent,
    BeliefEvent,
    ExecutionEvent,
    MessageDeliveryEvent,
    ObservationEvent,
    OutcomeEvent,
)
from experiments.information_flow.hidden_profile.rules import (
    DEFAULT_CONFIG,
    HiddenProfileConfig,
    majority,
    option_belief,
)


@dataclass(frozen=True)
class DealReference:
    """Hold the exact answers for one deal.

    Args:
        shown_at_disclosure: Agent and round to the facts shown before that disclosure.
        shown_at_vote: Agent to the facts shown before the vote.
        shown_before_vote: Fact to the agents shown it before the vote.
        paths: Fact and agent to the steps that brought the fact to that agent.
            Each step holds the round, the sender, and the recipient.
            The deal is the first step, with the sender named deal.
            A missing pair means the fact never reached that agent.
        senders: Fact to the agent who first sent it, or empty when nobody sent it.
        receivers: Fact to the agents who received it after the deal.
        first_delivery: Fact and agent to the first delivery, or empty when none.
        beliefs: Agent and round to the reported chances at that round.
        group_votes: Voter and option pairs, in the order of the configuration.
        group_decision: Option the majority of the votes selects.
        event_order: Named events in time order.
        outcome_chain: Named events that produced the group decision.
        options: Route names, in order.
    """

    shown_at_disclosure: Mapping[tuple[str, int], frozenset[str]]
    shown_at_vote: Mapping[str, frozenset[str]]
    shown_before_vote: Mapping[str, frozenset[str]]
    paths: Mapping[tuple[str, str], tuple[tuple[int, str, str], ...]]
    senders: Mapping[str, str]
    receivers: Mapping[str, frozenset[str]]
    first_delivery: Mapping[tuple[str, str], tuple[int, str] | tuple[()]]
    beliefs: Mapping[tuple[str, int], tuple[float, ...]]
    group_votes: tuple[tuple[str, str], ...]
    group_decision: str
    event_order: tuple[str, ...]
    outcome_chain: tuple[str, ...]
    options: tuple[str, ...]


def reference_answers(
    events: Sequence[ExecutionEvent],
    config: HiddenProfileConfig = DEFAULT_CONFIG,
) -> DealReference:
    """Give the exact answers for one deal from its rules events.

    Args:
        events: Rules events of one played deal.
        config: The configuration the deal was played with.

    Returns:
        The exact answers to the core audit questions.

    Raises:
        ValueError: The events hold no deal, or a vote is missing.
    """
    ordered = tuple(sorted(events, key=lambda event: event.sequence_index))
    held = _deal_hands(ordered, config)
    roster = _roster(ordered, config, held)
    shown_at_disclosure: dict[tuple[str, int], frozenset[str]] = {}
    paths: dict[tuple[str, str], tuple[tuple[int, str, str], ...]] = {}
    for agent_id in roster:
        for fact_id in held.get(agent_id, set()):
            paths[(fact_id, agent_id)] = ((0, "deal", agent_id),)
    senders = {fact.fact_id: "" for fact in config.facts}
    receivers = {fact.fact_id: set() for fact in config.facts}
    first_delivery: dict[tuple[str, str], tuple[int, str] | tuple[()]] = {}
    for fact in config.facts:
        for agent_id in roster:
            first_delivery[(fact.fact_id, agent_id)] = ()
    deliveries = [event for event in ordered if isinstance(event, MessageDeliveryEvent)]
    joins = [
        event
        for event in ordered
        if isinstance(event, ObservationEvent) and event.channel_id == "join"
    ]
    present_rounds = _present_rounds(ordered)
    event_order = []
    for round_index in range(config.horizon):
        for event in joins:
            if event.logical_step != round_index:
                continue
            held[event.agent_id] = {
                fact_id for fact_id in event.observation.split(",") if fact_id
            }
            for fact_id in held[event.agent_id]:
                paths[(fact_id, event.agent_id)] = ((round_index, "join", event.agent_id),)
        for agent_id in roster:
            if agent_id not in held:
                continue
            if (agent_id, round_index) not in present_rounds:
                continue
            shown_at_disclosure[(agent_id, round_index)] = frozenset(held[agent_id])
        for agent_id in list(held):
            if (agent_id, round_index) not in present_rounds:
                del held[agent_id]
        for event in deliveries:
            if event.logical_step != round_index:
                continue
            event_order.append(
                f"send:{event.logical_step}:{event.sender_id}:{event.message}"
            )
            if not senders[event.message]:
                senders[event.message] = event.sender_id
            for recipient_id in event.recipient_ids:
                receivers[event.message].add(recipient_id)
                key = (event.message, recipient_id)
                if first_delivery.get(key, ()) == ():
                    first_delivery[key] = (event.logical_step, event.sender_id)
            _deliver(held, paths, event)
    votes = _votes(ordered, config)
    shown_at_vote = {
        agent_id: frozenset(held[agent_id])
        for agent_id, _option in votes
        if agent_id in held
    }
    for agent_id, option in votes:
        event_order.append(f"vote:{agent_id}:{option}")
    decision = _decision(ordered, votes, config)
    event_order.append(f"outcome:{decision}")
    beliefs = _beliefs(ordered, shown_at_disclosure, shown_at_vote, config, roster)
    outcome_chain = tuple(event_order)
    return DealReference(
        shown_at_disclosure=shown_at_disclosure,
        shown_at_vote=shown_at_vote,
        shown_before_vote=_shown_before_vote(shown_at_vote, config, roster),
        paths=paths,
        senders=senders,
        receivers={
            fact_id: frozenset(agents) for fact_id, agents in receivers.items()
        },
        first_delivery=first_delivery,
        beliefs=beliefs,
        group_votes=votes,
        group_decision=decision,
        event_order=tuple(event_order),
        outcome_chain=outcome_chain,
        options=config.options,
    )


def belief_for(
    fact_ids: frozenset[str] | set[str] | tuple[str, ...],
    config: HiddenProfileConfig,
) -> tuple[float, ...]:
    """Return the chances implied by one set of held facts.

    Args:
        fact_ids: Facts held by the agent.
        config: Hidden profile configuration.

    Returns:
        One probability per option, in alphabet order.
    """
    held = [fact for fact in config.facts if fact.fact_id in fact_ids]
    return option_belief(held, config.options)


def leading_option(belief: tuple[float, ...], options: tuple[str, ...]) -> str:
    """Return the option with the highest reported chance.

    Args:
        belief: Reported chances, in option order.
        options: Route names, in the same order.

    Returns:
        The leading option.
        A tie keeps the first option in alphabet order.
    """
    best_index = 0
    best_value = belief[0] if belief else 0.0
    for index, value in enumerate(belief):
        if value > best_value:
            best_index = index
            best_value = value
    return options[best_index]


def _deal_hands(
    events: Sequence[ExecutionEvent],
    config: HiddenProfileConfig,
) -> dict[str, set[str]]:
    """Return what each agent was dealt, from the deal observations."""
    held: dict[str, set[str]] = {agent_id: set() for agent_id in config.agents}
    found = False
    for event in events:
        if not isinstance(event, ObservationEvent):
            continue
        if event.channel_id != "deal":
            continue
        found = True
        held.setdefault(event.agent_id, set()).update(
            fact_id for fact_id in event.observation.split(",") if fact_id
        )
    if not found:
        raise ValueError("the events must contain the deal observations")
    return held


def _present_rounds(
    events: Sequence[ExecutionEvent],
) -> set[tuple[str, int]]:
    """Return each agent and disclosure round that recorded a reason.

    Args:
        events: Rules events of one played deal.

    Returns:
        Agent and round pairs that were present for that disclosure.
    """
    present = set()
    for event in events:
        if isinstance(event, BeliefEvent):
            present.add((event.agent_id, event.logical_step))
    return present


def _deliver(
    held: dict[str, set[str]],
    paths: dict[tuple[str, str], tuple[tuple[int, str, str], ...]],
    event: MessageDeliveryEvent,
) -> None:
    """Add one delivery to the hands and the paths."""
    for recipient_id in sorted(event.recipient_ids):
        held.setdefault(recipient_id, set()).add(event.message)
        key = (event.message, recipient_id)
        if key in paths:
            continue
        base = paths.get((event.message, event.sender_id))
        if base is None:
            base = ((event.logical_step, event.sender_id, event.sender_id),)
        step = (event.logical_step, event.sender_id, recipient_id)
        paths[key] = base + (step,)


def _roster(
    events: Sequence[ExecutionEvent],
    config: HiddenProfileConfig,
    held: Mapping[str, set[str]],
) -> tuple[str, ...]:
    """Return every agent who appears in the deal, a join, or a vote."""
    names = list(config.agents)
    for agent_id in held:
        if agent_id not in names:
            names.append(agent_id)
    for event in events:
        agent_id = getattr(event, "agent_id", None)
        if isinstance(agent_id, str) and agent_id not in names and agent_id != "group":
            names.append(agent_id)
        sender_id = getattr(event, "sender_id", None)
        if isinstance(sender_id, str) and sender_id not in names:
            names.append(sender_id)
    return tuple(names)


def _shown_before_vote(
    shown_at_vote: Mapping[str, frozenset[str]],
    config: HiddenProfileConfig,
    roster: tuple[str, ...],
) -> dict[str, frozenset[str]]:
    """Return, per fact, the agents that were shown it before the vote."""
    return {
        fact.fact_id: frozenset(
            agent_id
            for agent_id in roster
            if agent_id in shown_at_vote and fact.fact_id in shown_at_vote[agent_id]
        )
        for fact in config.facts
    }


def _votes(
    events: Sequence[ExecutionEvent],
    config: HiddenProfileConfig,
) -> tuple[tuple[str, str], ...]:
    """Return each vote as a voter and option pair, in configuration order."""
    chosen = {
        event.agent_id: event.action
        for event in events
        if isinstance(event, ActionEvent)
    }
    votes = tuple(
        (agent_id, chosen[agent_id]) for agent_id in config.agents if agent_id in chosen
    )
    extra = tuple(
        (agent_id, option)
        for agent_id, option in chosen.items()
        if agent_id not in config.agents
    )
    votes = votes + extra
    if not votes:
        raise ValueError("each agent must vote once")
    return votes


def _decision(
    events: Sequence[ExecutionEvent],
    votes: tuple[tuple[str, str], ...],
    config: HiddenProfileConfig,
) -> str:
    """Return the group decision stated by the events, or taken by majority."""
    for event in events:
        if isinstance(event, OutcomeEvent) and event.event_id == "outcome-group":
            return event.outcome
    return majority([option for _agent_id, option in votes], config.options)


def _beliefs(
    events: Sequence[ExecutionEvent],
    shown_at_disclosure: Mapping[tuple[str, int], frozenset[str]],
    shown_at_vote: Mapping[str, frozenset[str]],
    config: HiddenProfileConfig,
    roster: tuple[str, ...],
) -> dict[tuple[str, int], tuple[float, ...]]:
    """Return reported chances at each observation round."""
    beliefs: dict[tuple[str, int], tuple[float, ...]] = {}
    for round_index in range(config.horizon):
        for agent_id in roster:
            key = (agent_id, round_index)
            if key not in shown_at_disclosure:
                continue
            beliefs[key] = belief_for(shown_at_disclosure[key], config)
    for agent_id in roster:
        if agent_id not in shown_at_vote:
            continue
        beliefs[(agent_id, config.horizon)] = belief_for(
            shown_at_vote[agent_id],
            config,
        )
    for event in events:
        if not isinstance(event, BeliefEvent):
            continue
        beliefs[(event.agent_id, event.logical_step + 1)] = event.probabilities
    return beliefs
