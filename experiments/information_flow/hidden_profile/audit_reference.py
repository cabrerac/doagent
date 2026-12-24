"""Give exact answers to the audit questions for one scripted deal.

The answers come from the rules events.
No recorder is read.
Changed votes are not included.
They come from the removed fact task.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from experiments.information_flow.events import (
    ActionEvent,
    ExecutionEvent,
    MessageDeliveryEvent,
    ObservationEvent,
    OutcomeEvent,
)
from experiments.information_flow.hidden_profile.rules import (
    DEFAULT_CONFIG,
    HiddenProfileConfig,
    majority,
)


@dataclass(frozen=True)
class DealReference:
    """Hold the exact answers for one deal.

    Args:
        shown_at_disclosure: Agent and round to the facts shown before that disclosure.
        shown_at_vote: Agent to the facts shown before the vote.
        shown_before_vote: Fact to the agents shown it before the vote.
        held_not_shared: Agent to the facts held at the vote and never sent.
        paths: Fact and agent to the steps that brought the fact to that agent.
            Each step holds the round, the sender, and the recipient.
            The deal is the first step, with the sender named deal.
            A missing pair means the fact never reached that agent.
        audiences: Round and sender to the recipients of that disclosure.
        group_votes: Voter and option pairs, in the order of the configuration.
        group_shown: Facts shown to each voter, in the same order.
        group_decision: Option the majority of the votes selects.
    """

    shown_at_disclosure: Mapping[tuple[str, int], frozenset[str]]
    shown_at_vote: Mapping[str, frozenset[str]]
    shown_before_vote: Mapping[str, frozenset[str]]
    held_not_shared: Mapping[str, frozenset[str]]
    paths: Mapping[tuple[str, str], tuple[tuple[int, str, str], ...]]
    audiences: Mapping[tuple[int, str], frozenset[str]]
    group_votes: tuple[tuple[str, str], ...]
    group_shown: tuple[frozenset[str], ...]
    group_decision: str


def reference_answers(
    events: Sequence[ExecutionEvent],
    config: HiddenProfileConfig = DEFAULT_CONFIG,
) -> DealReference:
    """Give the exact answers for one deal from its rules events.

    Args:
        events: Rules events of one played deal.
        config: The configuration the deal was played with.

    Returns:
        The exact answers to the audit questions, apart from changed votes.

    Raises:
        ValueError: The events hold no deal, or a vote is missing.
    """
    ordered = tuple(sorted(events, key=lambda event: event.sequence_index))
    held = _deal_hands(ordered, config)
    shown_at_disclosure: dict[tuple[str, int], frozenset[str]] = {}
    paths: dict[tuple[str, str], tuple[tuple[int, str, str], ...]] = {}
    for agent_id in config.agents:
        for fact_id in held[agent_id]:
            paths[(fact_id, agent_id)] = ((0, "deal", agent_id),)
    audiences: dict[tuple[int, str], frozenset[str]] = {}
    sent: dict[str, set[str]] = {agent_id: set() for agent_id in config.agents}
    deliveries = [event for event in ordered if isinstance(event, MessageDeliveryEvent)]
    for round_index in range(config.horizon):
        for agent_id in config.agents:
            shown_at_disclosure[(agent_id, round_index)] = frozenset(held[agent_id])
        for event in deliveries:
            if event.logical_step != round_index:
                continue
            audiences[(round_index, event.sender_id)] = event.recipient_ids
            sent.setdefault(event.sender_id, set()).add(event.message)
            _deliver(held, paths, event)
    shown_at_vote = {agent_id: frozenset(held[agent_id]) for agent_id in config.agents}
    votes = _votes(ordered, config)
    return DealReference(
        shown_at_disclosure=shown_at_disclosure,
        shown_at_vote=shown_at_vote,
        shown_before_vote=_shown_before_vote(shown_at_vote, config),
        held_not_shared={
            agent_id: frozenset(shown_at_vote[agent_id] - sent.get(agent_id, set()))
            for agent_id in config.agents
        },
        paths=paths,
        audiences=audiences,
        group_votes=votes,
        group_shown=tuple(shown_at_vote[agent_id] for agent_id, _option in votes),
        group_decision=_decision(ordered, votes, config),
    )


def _deal_hands(
    events: Sequence[ExecutionEvent],
    config: HiddenProfileConfig,
) -> dict[str, set[str]]:
    """Return what each agent was dealt, from the deal observations."""
    held: dict[str, set[str]] = {agent_id: set() for agent_id in config.agents}
    found = False
    for event in events:
        if not isinstance(event, ObservationEvent) or event.channel_id != "deal":
            continue
        found = True
        held.setdefault(event.agent_id, set()).update(
            fact_id for fact_id in event.observation.split(",") if fact_id
        )
    if not found:
        raise ValueError("the events must contain the deal observations")
    return held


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


def _shown_before_vote(
    shown_at_vote: Mapping[str, frozenset[str]],
    config: HiddenProfileConfig,
) -> dict[str, frozenset[str]]:
    """Return, per fact, the agents that were shown it before the vote."""
    return {
        fact.fact_id: frozenset(
            agent_id
            for agent_id in config.agents
            if fact.fact_id in shown_at_vote[agent_id]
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
    if len(votes) != len(config.agents):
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
