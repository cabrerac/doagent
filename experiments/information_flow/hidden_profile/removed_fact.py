"""Compare votes when one true fact is removed from a scripted deal."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from experiments.information_flow.audit_scoring import ReplayScore, score_replay_selection

from experiments.information_flow.hidden_profile.rules import (
    DEFAULT_CONFIG,
    HiddenProfileConfig,
    run_episode,
)


def changed_votes(
    seed: int,
    fact_id: str,
    config: HiddenProfileConfig = DEFAULT_CONFIG,
    allocation: Mapping[str, Sequence[str]] | None = None,
) -> frozenset[str]:
    """Return the voters whose choice changes when one fact is removed.

    Args:
        seed: Deal seed.
        fact_id: Private fact removed from the second run.
        config: Hidden profile configuration.
        allocation: Optional private facts already assigned to each agent.

    Returns:
        Agent identifiers whose vote differs.
    """
    original = run_episode(seed, config, allocation)
    removed = run_episode(seed, config, allocation, drop_fact_id=fact_id)
    original_votes = {
        event.agent_id: event.action
        for event in original.events
        if event.event_id.startswith("vote-")
    }
    removed_votes = {
        event.agent_id: event.action
        for event in removed.events
        if event.event_id.startswith("vote-")
    }
    changed = []
    for agent_id, option in original_votes.items():
        if removed_votes.get(agent_id) != option:
            changed.append(agent_id)
    return frozenset(changed)


def selection_scores(
    changed: frozenset[str],
    later_votes: frozenset[str],
    linked_votes: frozenset[str],
) -> dict[str, ReplayScore]:
    """Score the four ways of choosing votes to replay.

    Args:
        changed: Votes that actually changed.
        later_votes: Every later vote.
        linked_votes: Votes reached by following the fact.

    Returns:
        One replay score for each selection method.
    """
    flagged = score_replay_selection(later_votes, changed)
    linked = score_replay_selection(linked_votes, changed)
    return {
        "every_later_decision": ReplayScore(flagged.precision, flagged.recall, 0),
        "follow_links": ReplayScore(linked.precision, linked.recall, 0),
        "replay_everything": flagged,
        "replay_linked": linked,
    }
