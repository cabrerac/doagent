"""Test the three scripted Hidden Profile sizes."""

from __future__ import annotations

import unittest

from experiments.information_flow.hidden_profile.audit_reference import reference_answers
from experiments.information_flow.hidden_profile.reference import reference_report
from experiments.information_flow.hidden_profile.rules import (
    DEFAULT_CONFIG,
    FIVE_AGENT_CONFIG,
    SCRIPTED_CONFIGS,
    TEN_AGENT_CONFIG,
    HiddenProfileRules,
    unique_leader,
    run_episode,
)


class HiddenProfileSizeTests(unittest.TestCase):
    """Check the three-agent, five-agent, and ten-agent games."""

    def test_named_configs_are_the_three_sizes(self) -> None:
        """Keep the named map aligned with the three configurations."""
        self.assertEqual(
            tuple(SCRIPTED_CONFIGS),
            ("three", "five", "ten"),
        )
        self.assertIs(SCRIPTED_CONFIGS["three"], DEFAULT_CONFIG)
        self.assertIs(SCRIPTED_CONFIGS["five"], FIVE_AGENT_CONFIG)
        self.assertIs(SCRIPTED_CONFIGS["ten"], TEN_AGENT_CONFIG)
        self.assertEqual(len(DEFAULT_CONFIG.agents), 3)
        self.assertEqual(len(FIVE_AGENT_CONFIG.agents), 5)
        self.assertEqual(len(TEN_AGENT_CONFIG.agents), 10)

    def test_each_size_is_a_hidden_profile(self) -> None:
        """Require shared facts to favour a different option from the full set."""
        for config in SCRIPTED_CONFIGS.values():
            shared = tuple(fact for fact in config.facts if fact.shared)
            self.assertEqual(unique_leader(shared, config.options), "route-tunnel")
            self.assertEqual(unique_leader(config.facts, config.options), "route-hill")
            self.assertEqual(config.horizon, 3)

    def test_opening_hands_hide_the_correct_option(self) -> None:
        """Check that no opening hand uniquely favours the hill route."""
        for config in SCRIPTED_CONFIGS.values():
            for seed in range(12):
                rules = HiddenProfileRules(config)
                observations = rules.reset(seed=seed)
                for observation in observations.values():
                    held = tuple(
                        fact
                        for fact in config.facts
                        if fact.fact_id
                        in {item["fact_id"] for item in observation["held_facts"]}
                    )
                    self.assertNotEqual(
                        unique_leader(held, config.options),
                        "route-hill",
                    )

    def test_three_agent_default_keeps_the_eighteen_deals(self) -> None:
        """Keep the current three-agent game and its 18 deals."""
        self.assertEqual(
            DEFAULT_CONFIG.agents,
            ("agent-a", "agent-b", "agent-c"),
        )
        self.assertEqual(
            tuple(fact.fact_id for fact in DEFAULT_CONFIG.facts),
            ("f1", "f2", "f3", "f4", "f5", "f6"),
        )
        report = reference_report()
        self.assertEqual(len(report.deals), 18)
        self.assertTrue(
            all(deal.group_decision == "route-hill" for deal in report.deals)
        )

    def test_five_agent_seeds_finish(self) -> None:
        """Play the first twenty five-agent seeds through to a vote."""
        for seed in range(20):
            episode = run_episode(seed, FIVE_AGENT_CONFIG)
            self.assertEqual(episode.correct_option, "route-hill")
            self.assertIn(episode.group_decision, FIVE_AGENT_CONFIG.options)
            self.assertEqual(len(episode.allocation), 5)

    def test_ten_agent_sample_has_both_group_results(self) -> None:
        """Find both a correct and a wrong group decision in a short sample."""
        decisions = {
            run_episode(seed, TEN_AGENT_CONFIG).group_decision
            for seed in range(40)
        }
        self.assertIn("route-hill", decisions)
        self.assertIn("route-tunnel", decisions)

    def test_ten_agent_audit_answers_can_be_built(self) -> None:
        """Build the audit answers from one ten-agent deal."""
        episode = run_episode(0, TEN_AGENT_CONFIG)
        answers = reference_answers(episode.events, TEN_AGENT_CONFIG)
        self.assertEqual(len(answers.group_votes), 10)
        self.assertEqual(answers.group_decision, episode.group_decision)
        self.assertEqual(set(answers.shown_at_vote), set(TEN_AGENT_CONFIG.agents))


if __name__ == "__main__":
    unittest.main()
