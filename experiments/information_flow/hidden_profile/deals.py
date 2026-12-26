"""List the distinct deals of a scripted Hidden Profile game."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from itertools import permutations
from math import factorial

from experiments.information_flow.hidden_profile.rules import (
    HiddenProfileConfig,
    _assign_private_facts,
    unique_leader,
)

MAX_LISTED_SHUFFLES = 100_000


@dataclass(frozen=True)
class DealListing:
    """Hold each distinct deal and how often the shuffles produce it.

    Args:
        allocations: Distinct private-fact assignments, in sorted order.
        counts: Shuffle outcomes that produce the matching allocation.
        shuffle_count: Number of equally likely shuffle outcomes.
    """

    allocations: tuple[tuple[tuple[str, tuple[str, ...]], ...], ...]
    counts: tuple[int, ...]
    shuffle_count: int


def list_deals(config: HiddenProfileConfig) -> DealListing:
    """List every distinct deal of one configuration.

    Args:
        config: Hidden profile configuration.

    Returns:
        The distinct deals and their shuffle counts.

    Raises:
        ValueError: The complete facts name no option, or there are too many shuffles to list.
    """
    correct = unique_leader(config.facts, config.options)
    if correct is None:
        raise ValueError("the complete facts must name one option")
    decisive = []
    others = []
    for fact in config.facts:
        if fact.shared:
            continue
        if fact.option == correct:
            decisive.append(fact)
        else:
            others.append(fact)
    shuffle_count = (
        factorial(len(config.agents))
        * factorial(len(decisive))
        * factorial(len(others))
    )
    if shuffle_count > MAX_LISTED_SHUFFLES:
        raise ValueError("the deals are too many to list")
    counts: Counter[tuple[tuple[str, tuple[str, ...]], ...]] = Counter()
    for order in permutations(config.agents):
        for decisive_order in permutations(decisive):
            for other_order in permutations(others):
                _hands, dealt = _assign_private_facts(
                    config,
                    order,
                    decisive_order,
                    other_order,
                    correct,
                )
                allocation = []
                for agent_id in config.agents:
                    allocation.append((agent_id, dealt[agent_id]))
                counts[tuple(allocation)] += 1
    ordered = sorted(counts.items())
    allocations = []
    deal_counts = []
    for allocation, count in ordered:
        allocations.append(allocation)
        deal_counts.append(count)
    listed_shuffles = 0
    for count in deal_counts:
        listed_shuffles += count
    return DealListing(
        allocations=tuple(allocations),
        counts=tuple(deal_counts),
        shuffle_count=listed_shuffles,
    )
