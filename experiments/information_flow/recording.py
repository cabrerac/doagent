"""Hold one captured run in a form the recording baselines can copy."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ShownObservation:
    """Hold what one agent was shown at one round.

    Args:
        agent_id: Agent that was shown the observation.
        round_index: Observation round.
        phase: disclose, vote, or done.
        held_fact_ids: Facts held at that round.
        received_fact_ids: Facts received in that round.
        audience: Agents allowed to read the observation.
        belief: Reported chances at that round, or empty when none were stored.
    """

    agent_id: str
    round_index: int
    phase: str
    held_fact_ids: tuple[str, ...]
    received_fact_ids: tuple[str, ...]
    audience: tuple[str, ...]
    belief: tuple[float, ...] = ()


@dataclass(frozen=True)
class AgentAction:
    """Hold one disclose or vote.

    Args:
        agent_id: Agent that acted.
        round_index: Session round of the action.
        kind: disclose or vote.
        fact_id: Fact sent, or None when nothing was sent.
        recipients: Agents named as recipients.
        option: Voted option, or None for a disclosure.
    """

    agent_id: str
    round_index: int
    kind: str
    fact_id: str | None
    recipients: tuple[str, ...]
    option: str | None


@dataclass(frozen=True)
class RunCapture:
    """Hold the observations and actions of one run.

    Args:
        agents: Agent identifiers, in order.
        fact_ids: Fact identifiers, in order.
        observations: Observations written during the run.
        actions: Disclose and vote actions, in order.
        options: Route names, in order.
    """

    agents: tuple[str, ...]
    fact_ids: tuple[str, ...]
    observations: tuple[ShownObservation, ...]
    actions: tuple[AgentAction, ...]
    options: tuple[str, ...] = ()


def opening_hands(capture: RunCapture) -> dict[str, tuple[str, ...]]:
    """Return the facts held at the first observation of each agent.

    Args:
        capture: Captured run.

    Returns:
        Agent identifier to the opening held facts.
    """
    hands: dict[str, tuple[str, ...]] = {}
    first_round: dict[str, int] = {}
    for observation in capture.observations:
        current = first_round.get(observation.agent_id)
        if current is not None and observation.round_index >= current:
            continue
        first_round[observation.agent_id] = observation.round_index
        hands[observation.agent_id] = observation.held_fact_ids
    return hands


def vote_hands(capture: RunCapture) -> dict[str, tuple[str, ...]]:
    """Return the facts held at the vote observation of each agent.

    Args:
        capture: Captured run.

    Returns:
        Agent identifier to the facts held at the vote.
    """
    hands: dict[str, tuple[str, ...]] = {}
    for observation in capture.observations:
        if observation.phase != "vote":
            continue
        hands[observation.agent_id] = observation.held_fact_ids
    return hands


def votes(capture: RunCapture) -> tuple[tuple[str, str], ...]:
    """Return each vote as a voter and option pair.

    Args:
        capture: Captured run.

    Returns:
        Votes in agent order.
    """
    chosen = {}
    for action in capture.actions:
        if action.kind == "vote" and action.option is not None:
            chosen[action.agent_id] = action.option
    pairs = []
    for agent_id in capture.agents:
        pairs.append((agent_id, chosen[agent_id]))
    return tuple(pairs)
