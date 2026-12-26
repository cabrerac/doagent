"""Draw the fixed Hidden Profile sample and count its quantities."""

from __future__ import annotations

from dataclasses import dataclass
from math import sqrt
import random

from experiments.information_flow.hidden_profile.reference import (
    DealRecord,
    ReferenceReport,
    deal_record_from_episode,
    report_from_deals,
)
from experiments.information_flow.hidden_profile.rules import (
    TEN_AGENT_CONFIG,
    HiddenProfileConfig,
    run_episode,
)

SAMPLE_SIZE = 1000
SAMPLE_SEED = 0
INTERVAL_Z = 1.96


@dataclass(frozen=True)
class SampleShare:
    """Hold one sampled share and its 95 percent interval.

    Args:
        name: Quantity being estimated.
        share: Sample share.
        low: Low end of the interval.
        high: High end of the interval.
        sample_size: Number of drawn deals.
    """

    name: str
    share: float
    low: float
    high: float
    sample_size: int


@dataclass(frozen=True)
class SampleReport:
    """Hold the fixed sample, its information counts, and the wrong-decision share.

    Args:
        seeds: Seeds drawn for the sample.
        report: Information counts computed from the sampled deals.
        wrong_decision: Share of deals whose group decision is wrong.
    """

    seeds: tuple[int, ...]
    report: ReferenceReport
    wrong_decision: SampleShare


def draw_seeds(size: int = SAMPLE_SIZE, seed: int = SAMPLE_SEED) -> tuple[int, ...]:
    """Draw the fixed list of episode seeds.

    Args:
        size: Number of seeds to draw.
        seed: Seed of the draw itself.

    Returns:
        The episode seeds, in draw order.

    Raises:
        ValueError: The size is not a positive integer.
    """
    if isinstance(size, bool) or not isinstance(size, int) or size < 1:
        raise ValueError("size must be a positive integer")
    generator = random.Random(seed)
    seeds = []
    for _ in range(size):
        seeds.append(generator.randrange(1_000_000_000))
    return tuple(seeds)


def play_sampled_deals(
    config: HiddenProfileConfig = TEN_AGENT_CONFIG,
    size: int = SAMPLE_SIZE,
    seed: int = SAMPLE_SEED,
) -> tuple[DealRecord, ...]:
    """Play one sampled deal for each drawn seed.

    Args:
        config: Hidden profile configuration.
        size: Number of deals to draw.
        seed: Seed of the draw itself.

    Returns:
        The played sample, one record per draw.
    """
    seeds = draw_seeds(size, seed)
    deals = []
    for episode_seed in seeds:
        episode = run_episode(episode_seed, config)
        deals.append(deal_record_from_episode(episode, config, count=1, total=size))
    return tuple(deals)


def sample_share(name: str, hits: int, sample_size: int) -> SampleShare:
    """Return a share and a normal 95 percent interval.

    Args:
        name: Quantity being estimated.
        hits: Number of deals that match the quantity.
        sample_size: Number of drawn deals.

    Returns:
        The share and its interval.

    Raises:
        ValueError: The sample size is not positive, or the hit count is impossible.
    """
    if isinstance(sample_size, bool) or not isinstance(sample_size, int) or sample_size < 1:
        raise ValueError("sample_size must be a positive integer")
    if isinstance(hits, bool) or not isinstance(hits, int) or hits < 0 or hits > sample_size:
        raise ValueError("hits must be between zero and the sample size")
    share = hits / sample_size
    spread = sqrt(share * (1.0 - share) / sample_size)
    low = share - INTERVAL_Z * spread
    high = share + INTERVAL_Z * spread
    if low < 0.0:
        low = 0.0
    if high > 1.0:
        high = 1.0
    return SampleShare(name, share, low, high, sample_size)


def sample_report(
    config: HiddenProfileConfig = TEN_AGENT_CONFIG,
    size: int = SAMPLE_SIZE,
    seed: int = SAMPLE_SEED,
) -> SampleReport:
    """Play the fixed sample and count its quantities.

    Args:
        config: Hidden profile configuration.
        size: Number of deals to draw.
        seed: Seed of the draw itself.

    Returns:
        The sampled deals, the information counts, and the wrong-decision share.
    """
    seeds = draw_seeds(size, seed)
    deals = play_sampled_deals(config, size, seed)
    wrong = 0
    for deal in deals:
        if deal.group_decision != deal.correct_option:
            wrong += 1
    report = report_from_deals(deals, size, config)
    return SampleReport(
        seeds=seeds,
        report=report,
        wrong_decision=sample_share("wrong_group_decision", wrong, size),
    )
