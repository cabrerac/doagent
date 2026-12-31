"""Test the removed-fact and membership situations."""

from __future__ import annotations

import tempfile
import unittest

from experiments.information_flow.audit_questions import audit_question
from experiments.information_flow.baselines import answer_question, build_baselines
from experiments.information_flow.hidden_profile.capture import capture_run
from experiments.information_flow.hidden_profile.membership import (
    DEFAULT_MEMBERSHIP,
    capture_membership_run,
    membership_records,
    run_membership_episode,
    score_membership,
)
from experiments.information_flow.hidden_profile.removed_fact import (
    changed_votes,
    selection_scores,
)
from experiments.information_flow.hidden_profile.rules import (
    DEFAULT_CONFIG,
    FIVE_AGENT_CONFIG,
    TEN_AGENT_CONFIG,
    run_episode,
)
from experiments.information_flow.queries import Answer


class RemovedFactTests(unittest.TestCase):
    """Check votes after one true fact is removed."""

    def test_three_five_and_ten_agent_removals(self) -> None:
        """Score the four selections on each game size."""
        cases = (
            (0, DEFAULT_CONFIG, "f3"),
            (0, FIVE_AGENT_CONFIG, "f3"),
            (1, TEN_AGENT_CONFIG, "f3"),
        )
        for seed, config, fact_id in cases:
            original = run_episode(seed, config)
            removed = run_episode(seed, config, drop_fact_id=fact_id)
            expected = []
            for agent_id, facts in original.allocation:
                kept = tuple(item for item in facts if item != fact_id)
                expected.append((agent_id, kept))
            self.assertEqual(removed.allocation, tuple(expected))
            changed = changed_votes(seed, fact_id, config)
            later = frozenset(config.agents)
            linked = []
            for event in original.events:
                if event.event_id.startswith("disclosure-") and getattr(event, "message", None) == fact_id:
                    linked.extend(event.recipient_ids)
                    linked.append(event.sender_id)
            holder = None
            for agent_id, facts in original.allocation:
                if fact_id in facts:
                    holder = agent_id
            if holder is not None:
                linked.append(holder)
            scores = selection_scores(changed, later, frozenset(linked))
            self.assertEqual(scores["every_later_decision"].replays, 0)
            self.assertEqual(scores["follow_links"].replays, 0)
            self.assertEqual(scores["replay_everything"].replays, len(config.agents))
            self.assertEqual(scores["replay_linked"].replays, len(frozenset(linked)))
            self.assertGreaterEqual(scores["replay_linked"].recall, 0.0)
            self.assertTrue(changed.issubset(later))
            self.assertNotEqual(original.events, removed.events)


class MembershipTests(unittest.TestCase):
    """Check logs that stay, logs that leave, and limited reads."""

    def test_ring_changes_when_agents_leave_and_join(self) -> None:
        """Pass facts on the ring that is present after each change."""
        from experiments.information_flow.hidden_profile.policies import scripted_policy
        from experiments.information_flow.hidden_profile.rules import HiddenProfileRules

        rules = HiddenProfileRules(FIVE_AGENT_CONFIG, DEFAULT_MEMBERSHIP)
        observations = rules.reset(seed=0, membership=DEFAULT_MEMBERSHIP)
        policies = {
            agent_id: scripted_policy(agent_id)
            for agent_id in rules.agents
        }
        actions = {
            agent_id: policies[agent_id](
                {"inputs": {"observation": observation}}
            )["choice"]["action"]
            for agent_id, observation in observations.items()
        }
        observations = rules.step(actions)["observations"]
        self.assertEqual(rules.present_agents(), ("agent-a", "agent-b", "agent-c", "agent-d"))
        self.assertEqual(observations["agent-d"]["recipients"], ("agent-a",))
        episode = run_membership_episode(0)
        voters = [
            event.agent_id
            for event in episode.events
            if event.event_id.startswith("vote-")
        ]
        self.assertNotIn(DEFAULT_MEMBERSHIP.leaving_agent, voters)
        self.assertIn(DEFAULT_MEMBERSHIP.newcomer, voters)

    def test_membership_cases_answer_the_questions(self) -> None:
        """Score every baseline and DOAgent in each membership case."""
        with tempfile.TemporaryDirectory() as folder:
            scores = score_membership(0, folder)
        by_name = {score.name: score for score in scores}
        self.assertEqual(by_name["full_trace:log_kept"].wrong, 0)
        self.assertEqual(by_name["full_trace:log_kept"].no_answer, 1)
        self.assertGreater(by_name["full_trace:log_kept"].correct, 159)
        self.assertEqual(by_name["doagent"].wrong, 0)
        self.assertEqual(by_name["doagent"].no_answer, 1)
        self.assertEqual(by_name["full_trace:log_lost"].wrong, 0)
        self.assertGreater(by_name["full_trace:log_lost"].no_answer, 0)
        self.assertGreater(by_name["outputs_only:log_lost"].no_answer, 0)
        self.assertEqual(by_name["log_position:log_lost"].wrong, 0)
        self.assertEqual(by_name["log_position:log_lost"].no_answer, 1)
        self.assertEqual(by_name["full_trace:newcomer_full"].wrong, 0)
        self.assertEqual(by_name["full_trace:newcomer_full"].no_answer, 1)
        self.assertGreater(
            by_name["full_trace:newcomer_later"].no_answer,
            by_name["full_trace:newcomer_full"].no_answer,
        )
        self.assertEqual(by_name["log_position:newcomer_later"].wrong, 0)
        self.assertGreater(
            by_name["log_position:newcomer_later"].no_answer,
            by_name["log_position:newcomer_full"].no_answer,
        )
        self.assertGreater(
            by_name["doagent:newcomer_later"].no_answer,
            by_name["doagent:newcomer_full"].no_answer,
        )

    def test_lost_log_hides_the_leaving_send(self) -> None:
        """Return no answer when the leaving agent took the only copy of a send."""
        with tempfile.TemporaryDirectory() as folder:
            capture, _records, _episode = capture_membership_run(0, folder)
            cases = membership_records(capture, b"hidden-profile-receipts")
        kept = answer_question(
            cases["full_trace:log_kept"],
            audit_question("group_decision"),
        )
        self.assertEqual(kept.kind, "exact")
        lost = answer_question(
            cases["outputs_only:log_lost"],
            audit_question("acted"),
            agent_id=DEFAULT_MEMBERSHIP.leaving_agent,
            round_index=1,
        )
        self.assertEqual(lost, Answer("unknown"))

    def test_newcomer_read_limit_hides_early_rounds(self) -> None:
        """Hide records written before the join."""
        with tempfile.TemporaryDirectory() as folder:
            capture, _records, _episode = capture_membership_run(0, folder)
            built = build_baselines(capture, b"hidden-profile-receipts")
            cases = membership_records(capture, b"hidden-profile-receipts")
        later_reads = cases["log_position:newcomer_later"].reads
        self.assertTrue(later_reads)
        self.assertTrue(
            all(
                int(read["round_index"]) >= DEFAULT_MEMBERSHIP.join_after_round
                for read in later_reads
            )
        )
        self.assertGreater(
            len(built["log_position"].reads),
            len(cases["log_position:newcomer_later"].reads),
        )
        self.assertEqual(
            len(built["log_position"].reads),
            len(cases["log_position:newcomer_full"].reads),
        )
        later_rows = cases["full_trace:newcomer_later"].agent_logs["agent-a"]
        self.assertTrue(later_rows)
        self.assertTrue(
            all(
                int(row["round_index"]) >= DEFAULT_MEMBERSHIP.join_after_round
                for row in later_rows
                if row.get("kind") == "observation"
            )
        )

    def test_removed_observations_on_each_size(self) -> None:
        """Return no answer after the shown lists are removed."""
        configs = (DEFAULT_CONFIG, FIVE_AGENT_CONFIG, TEN_AGENT_CONFIG)
        seeds = (0, 0, 1)
        for config, seed in zip(configs, seeds, strict=True):
            with tempfile.TemporaryDirectory() as folder:
                capture, _records = capture_run(seed, folder, config)
                built = build_baselines(capture, b"hidden-profile-receipts")
            from experiments.information_flow.baselines import without_observations

            stripped = without_observations(built["full_trace"])
            answer = answer_question(
                stripped,
                audit_question("looking_at"),
                agent_id=config.agents[0],
                round_index=config.horizon,
            )
            self.assertEqual(answer.kind, "unknown")


if __name__ == "__main__":
    unittest.main()
