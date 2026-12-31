"""Test capture, baseline records, and audit answers on one scripted deal."""

from __future__ import annotations

import ast
import tempfile
import unittest
from pathlib import Path

from experiments.information_flow.audit_questions import audit_question
from experiments.information_flow.baselines import (
    BASELINE_NAMES,
    answer_question,
    answer_work,
    build_baselines,
    without_observations,
)
from experiments.information_flow.hidden_profile.audit_reference import reference_answers
from experiments.information_flow.hidden_profile.capture import capture_run
from experiments.information_flow.hidden_profile.rules import (
    DEFAULT_CONFIG,
    FIVE_AGENT_CONFIG,
    TEN_AGENT_CONFIG,
    run_episode,
)
from experiments.information_flow.hidden_profile.sample_deals import draw_seeds
from experiments.information_flow.hidden_profile.score_baselines import (
    score_deal,
    score_listed,
)
from experiments.information_flow.queries import Answer
from experiments.information_flow.recording import opening_hands, vote_hands, votes


MODULES = (
    "experiments/information_flow/recording.py",
    "experiments/information_flow/baselines.py",
)


class RecordingBaselineTests(unittest.TestCase):
    """Check one captured deal and the six baseline answers."""

    def test_shared_modules_import_neither_framework(self) -> None:
        """Keep the shared recording modules free of framework imports."""
        root = Path(__file__).resolve().parents[1]
        for relative in MODULES:
            tree = ast.parse((root / relative).read_text(encoding="utf-8"))
            imported = [
                alias.name
                for node in ast.walk(tree)
                if isinstance(node, ast.Import)
                for alias in node.names
            ]
            imported.extend(
                node.module or ""
                for node in ast.walk(tree)
                if isinstance(node, ast.ImportFrom)
            )
            self.assertFalse(
                any(
                    name.startswith(
                        (
                            "doagent",
                            "marble",
                            "experiments.information_flow.hidden_profile",
                        )
                    )
                    for name in imported
                ),
                relative,
            )

    def test_capture_reads_one_session(self) -> None:
        """Copy observations, actions, hands, and votes from one session."""
        with tempfile.TemporaryDirectory() as folder:
            capture, _records = capture_run(0, folder)
        self.assertEqual(capture.agents, DEFAULT_CONFIG.agents)
        self.assertEqual(len(capture.observations), 15)
        self.assertEqual(len(capture.actions), 12)
        self.assertEqual(opening_hands(capture)["agent-a"], ("f1", "f2", "f4"))
        self.assertEqual(votes(capture)[0], ("agent-a", "route-hill"))
        self.assertIn("f3", vote_hands(capture)["agent-a"])

    def test_one_run_builds_six_baselines(self) -> None:
        """Build all six baselines from one session."""
        with tempfile.TemporaryDirectory() as folder:
            capture, _records = capture_run(0, folder)
            built = build_baselines(capture, b"hidden-profile-receipts")
        self.assertEqual(tuple(built), BASELINE_NAMES)
        self.assertEqual(built["outputs_only"].joins, 2)
        self.assertEqual(built["log_position"].joins, 0)
        self.assertEqual(built["outputs_only"].agent_logs["agent-a"][0]["kind"], "action")
        self.assertEqual(built["full_trace"].agent_logs["agent-a"][0]["kind"], "observation")

    def test_complete_baselines_match_the_reference(self) -> None:
        """Match the complete baselines to the exact answers of one deal."""
        episode = run_episode(0)
        reference = reference_answers(episode.events)
        with tempfile.TemporaryDirectory() as folder:
            capture, _records = capture_run(0, folder)
            built = build_baselines(capture, b"hidden-profile-receipts")
        for name in ("full_trace", "typed_sources", "signed_receipts", "log_position"):
            record = built[name]
            for agent_id in DEFAULT_CONFIG.agents:
                answer = answer_question(
                    record,
                    audit_question("looking_at"),
                    agent_id=agent_id,
                    round_index=3,
                )
                self.assertEqual(answer.value, reference.shown_at_vote[agent_id])
            group = answer_question(record, audit_question("group_decision"))
            self.assertEqual(group.value, reference.group_votes)
            path = answer_question(
                record,
                audit_question("fact_path"),
                agent_id="agent-a",
                fact_id="f3",
            )
            self.assertEqual(path.value, reference.paths[("f3", "agent-a")])

    def test_outputs_only_cannot_answer_looking_at(self) -> None:
        """Return no answer when the shown list was never stored."""
        with tempfile.TemporaryDirectory() as folder:
            capture, _records = capture_run(0, folder)
            built = build_baselines(capture, b"hidden-profile-receipts")
        answer = answer_question(
            built["outputs_only"],
            audit_question("looking_at"),
            agent_id="agent-a",
            round_index=3,
        )
        self.assertEqual(answer, Answer("unknown"))
        sent = answer_question(
            built["outputs_only"],
            audit_question("sent"),
            fact_id="f1",
        )
        self.assertEqual(sent.kind, "exact")

    def test_one_deal_score_reports_ties(self) -> None:
        """Score one deal and keep ties as ties."""
        with tempfile.TemporaryDirectory() as folder:
            scores = score_deal(0, folder)
        by_name = {score.name: score for score in scores}
        self.assertEqual(by_name["full_trace"].wrong, 0)
        self.assertGreater(by_name["full_trace"].correct, 0)
        self.assertEqual(by_name["doagent"].wrong, 0)
        self.assertEqual(by_name["outputs_only"].wrong, 0)
        self.assertGreater(by_name["outputs_only"].no_answer, 0)
        self.assertIn("shown_before", by_name["full_trace"].question_scores)
        self.assertEqual(by_name["log_position"].joins, 0)
        self.assertEqual(by_name["full_trace"].joins, 2)

    def test_one_deal_counts_answer_work(self) -> None:
        """Count logs, rows, and joins used to answer one deal."""
        with tempfile.TemporaryDirectory() as folder:
            capture, _records = capture_run(0, folder)
            built = build_baselines(capture, b"hidden-profile-receipts")
            scores = score_deal(0, folder)
        shown = answer_work(
            built["full_trace"],
            audit_question("looking_at"),
            agent_id="agent-a",
            round_index=3,
        )
        before = answer_work(
            built["full_trace"],
            audit_question("shown_before"),
            fact_id="f1",
        )
        sent = answer_work(
            built["outputs_only"],
            audit_question("sent"),
            fact_id="f1",
        )
        self.assertEqual(shown.logs_opened, 1)
        self.assertEqual(shown.joins, 0)
        self.assertEqual(before.logs_opened, 3)
        self.assertEqual(before.joins, 2)
        self.assertEqual(sent.logs_opened, 3)
        self.assertEqual(sent.joins, 2)
        by_name = {score.name: score for score in scores}
        self.assertEqual(by_name["log_position"].answer_joins, 0)
        self.assertEqual(by_name["doagent"].answer_joins, 0)
        self.assertGreater(by_name["full_trace"].answer_joins, 0)
        self.assertGreater(by_name["full_trace"].logs_opened, 0)
        self.assertGreater(by_name["doagent"].logs_opened, 0)
        self.assertGreater(by_name["doagent"].read_seconds, 0.0)

    def test_eighteen_deals_are_scored(self) -> None:
        """Score all 18 three-agent deals."""
        with tempfile.TemporaryDirectory() as folder:
            reports = score_listed(folder)
        self.assertEqual(len(reports), 18)
        for scores in reports:
            by_name = {score.name: score for score in scores}
            self.assertEqual(by_name["full_trace"].wrong, 0)
            self.assertEqual(by_name["doagent"].wrong, 0)
            self.assertEqual(by_name["outputs_only"].wrong, 0)

    def test_removed_observations_give_no_answer(self) -> None:
        """Return no answer after the shown lists are removed."""
        with tempfile.TemporaryDirectory() as folder:
            capture, _records = capture_run(0, folder)
            built = build_baselines(capture, b"hidden-profile-receipts")
        for name in BASELINE_NAMES:
            stripped = without_observations(built[name])
            answer = answer_question(
                stripped,
                audit_question("looking_at"),
                agent_id="agent-a",
                round_index=3,
            )
            self.assertEqual(answer.kind, "unknown")

    def test_building_does_not_change_the_capture(self) -> None:
        """Leave the captured observations and votes unchanged after building."""
        with tempfile.TemporaryDirectory() as folder:
            capture, _records = capture_run(0, folder)
        before_observations = capture.observations
        before_actions = capture.actions
        build_baselines(capture, b"hidden-profile-receipts")
        self.assertEqual(capture.observations, before_observations)
        self.assertEqual(capture.actions, before_actions)

    def test_one_five_agent_deal_is_scored(self) -> None:
        """Score one five-agent deal."""
        with tempfile.TemporaryDirectory() as folder:
            scores = score_deal(0, folder, FIVE_AGENT_CONFIG)
        by_name = {score.name: score for score in scores}
        self.assertEqual(by_name["full_trace"].wrong, 0)
        self.assertEqual(by_name["doagent"].wrong, 0)
        self.assertEqual(by_name["outputs_only"].wrong, 0)

    def test_one_ten_agent_sample_deal_is_scored(self) -> None:
        """Score one ten-agent deal from the fixed sample."""
        seed = draw_seeds()[0]
        with tempfile.TemporaryDirectory() as folder:
            scores = score_deal(seed, folder, TEN_AGENT_CONFIG)
        by_name = {score.name: score for score in scores}
        self.assertEqual(by_name["full_trace"].wrong, 0)
        self.assertEqual(by_name["doagent"].wrong, 0)
        self.assertEqual(by_name["outputs_only"].wrong, 0)


if __name__ == "__main__":
    unittest.main()
