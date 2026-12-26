"""Test exact and sampled counts for the larger Hidden Profile games."""

from __future__ import annotations

import unittest

from experiments.information_flow.hidden_profile.audit_reference import reference_answers
from experiments.information_flow.hidden_profile.reference import reference_report
from experiments.information_flow.hidden_profile.rules import (
    DEFAULT_CONFIG,
    FIVE_AGENT_CONFIG,
    TEN_AGENT_CONFIG,
    run_episode,
)
from experiments.information_flow.hidden_profile.sample_deals import (
    SAMPLE_SIZE,
    draw_seeds,
    sample_report,
)


class HiddenProfileLargerCountTests(unittest.TestCase):
    """Check the five-agent list and the ten-agent sample."""

    @classmethod
    def setUpClass(cls) -> None:
        """Play the five-agent list and the ten-agent sample once."""
        cls.five = reference_report(FIVE_AGENT_CONFIG)
        cls.sample = sample_report()

    def test_three_agent_report_keeps_eighteen_deals(self) -> None:
        """Keep the current three-agent deal count."""
        report = reference_report(DEFAULT_CONFIG)
        self.assertEqual(len(report.deals), 18)

    def test_five_agent_report_lists_every_deal(self) -> None:
        """Count the 480 five-agent deals exactly."""
        self.assertEqual(len(self.five.deals), 480)
        self.assertEqual(self.five.bridge_fact_id, "f7")
        for deal in self.five.deals:
            self.assertEqual(deal.group_decision, "route-hill")
        self.assertGreater(self.five.bridge_holder_entropy, 0.0)
        self.assertEqual(len(self.five.belief_entropy), 15)

    def test_ten_agent_sample_is_fixed(self) -> None:
        """Draw the same 1000 seeds twice."""
        self.assertEqual(SAMPLE_SIZE, 1000)
        self.assertEqual(len(self.sample.seeds), 1000)
        self.assertEqual(self.sample.seeds, draw_seeds())
        self.assertEqual(len(self.sample.report.deals), 1000)

    def test_ten_agent_sample_has_both_group_results(self) -> None:
        """Find both a correct and a wrong group decision in the sample."""
        decisions = set()
        for deal in self.sample.report.deals:
            decisions.add(deal.group_decision)
        self.assertIn("route-hill", decisions)
        self.assertIn("route-tunnel", decisions)

    def test_wrong_decision_interval_contains_the_share(self) -> None:
        """Keep the sample share inside its reported interval."""
        share = self.sample.wrong_decision
        self.assertEqual(share.sample_size, 1000)
        self.assertGreater(share.share, 0.0)
        self.assertLess(share.share, 1.0)
        self.assertLessEqual(share.low, share.share)
        self.assertGreaterEqual(share.high, share.share)

    def test_sample_report_has_the_information_counts(self) -> None:
        """Count the sampled bridge fact and the reported beliefs."""
        report = self.sample.report
        self.assertEqual(report.bridge_fact_id, "f10")
        self.assertGreater(report.bridge_holder_entropy, 0.0)
        self.assertEqual(len(report.belief_entropy), 30)

    def test_sampled_deal_has_audit_answers(self) -> None:
        """Build the audit answers from one sampled ten-agent deal."""
        seed = self.sample.seeds[0]
        episode = run_episode(seed, TEN_AGENT_CONFIG)
        answers = reference_answers(episode.events, TEN_AGENT_CONFIG)
        self.assertEqual(len(answers.group_votes), 10)
        self.assertEqual(answers.group_decision, episode.group_decision)


if __name__ == "__main__":
    unittest.main()
