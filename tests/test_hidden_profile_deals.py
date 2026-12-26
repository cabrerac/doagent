"""Test listing of distinct Hidden Profile deals."""

from __future__ import annotations

import unittest

from experiments.information_flow.hidden_profile.deals import list_deals
from experiments.information_flow.hidden_profile.reference import reference_report
from experiments.information_flow.hidden_profile.rules import (
    DEFAULT_CONFIG,
    FIVE_AGENT_CONFIG,
    TEN_AGENT_CONFIG,
    Fact,
    HiddenProfileConfig,
)


TWO_BRIDGE_CONFIG = HiddenProfileConfig(
    options=("route-hill", "route-tunnel", "route-bridge"),
    facts=(
        Fact("f1", "route-tunnel", 2, True),
        Fact("f2", "route-tunnel", 1, True),
        Fact("f3", "route-hill", 2, False),
        Fact("f4", "route-hill", 2, False),
        Fact("f5", "route-hill", 2, False),
        Fact("f6", "route-bridge", 1, False),
        Fact("f7", "route-bridge", 1, False),
    ),
    agents=("agent-a", "agent-b", "agent-c"),
    horizon=3,
)


class HiddenProfileDealListingTests(unittest.TestCase):
    """Check deal listing for the scripted sizes."""

    def test_three_agent_listing_matches_the_reference_report(self) -> None:
        """Keep the current 36 shuffles and 18 deals."""
        listing = list_deals(DEFAULT_CONFIG)
        report = reference_report()
        self.assertEqual(listing.shuffle_count, 36)
        self.assertEqual(len(listing.allocations), 18)
        for count in listing.counts:
            self.assertEqual(count, 2)
        self.assertEqual(len(report.deals), 18)
        listed = []
        for allocation in listing.allocations:
            listed.append(allocation)
        reported = []
        for deal in report.deals:
            reported.append(deal.allocation)
        self.assertEqual(listed, reported)

    def test_five_agent_listing_counts_every_deal(self) -> None:
        """List the 480 five-agent deals from 2880 shuffles."""
        listing = list_deals(FIVE_AGENT_CONFIG)
        self.assertEqual(listing.shuffle_count, 2880)
        self.assertEqual(len(listing.allocations), 480)
        self.assertEqual(len(listing.counts), 480)
        total = 0
        for count in listing.counts:
            total += count
        self.assertEqual(total, 2880)

    def test_ten_agent_listing_is_refused(self) -> None:
        """Refuse to list the ten-agent game."""
        with self.assertRaises(ValueError):
            list_deals(TEN_AGENT_CONFIG)

    def test_listing_allows_two_other_private_facts(self) -> None:
        """List a game that has two private bridge facts."""
        listing = list_deals(TWO_BRIDGE_CONFIG)
        self.assertGreater(listing.shuffle_count, 0)
        self.assertGreater(len(listing.allocations), 0)
        self.assertEqual(len(listing.allocations), len(listing.counts))
        for allocation in listing.allocations:
            dealt = []
            for _agent_id, fact_ids in allocation:
                dealt.extend(fact_ids)
            self.assertEqual(sorted(dealt), ["f3", "f4", "f5", "f6", "f7"])


if __name__ == "__main__":
    unittest.main()
