"""Test the audit questions, their scoring, and their reference answers."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

from experiments.information_flow.audit_questions import QUESTIONS, audit_question
from experiments.information_flow.audit_scoring import (
    count_verdicts,
    normalize,
    score_answer,
    score_replay_selection,
)
from experiments.information_flow.events import MessageDeliveryEvent
from experiments.information_flow.hidden_profile.audit_reference import reference_answers
from experiments.information_flow.hidden_profile.reference import reference_report
from experiments.information_flow.hidden_profile.rules import DEFAULT_CONFIG, run_episode
from experiments.information_flow.queries import Answer

MODULES = (
    "experiments/information_flow/audit_questions.py",
    "experiments/information_flow/audit_scoring.py",
    "experiments/information_flow/hidden_profile/audit_reference.py",
)


class AuditQuestionTests(unittest.TestCase):
    """Check the question list itself."""

    def test_fifteen_questions_in_order(self) -> None:
        """List the fifteen core questions with dimension and type."""
        self.assertEqual(
            [question.question_id for question in QUESTIONS],
            [
                "sent",
                "received",
                "acted",
                "group_decision",
                "event_order",
                "first_delivery",
                "looking_at",
                "shown_before",
                "earlier_records",
                "fact_path",
                "outcome_chain",
                "reported_reason",
                "why_decision",
                "reason_change",
                "reason_match",
            ],
        )
        self.assertEqual(
            [question.dimension for question in QUESTIONS],
            [
                "accountability",
                "accountability",
                "accountability",
                "accountability",
                "traceability",
                "traceability",
                "traceability",
                "traceability",
                "traceability",
                "traceability",
                "traceability",
                "explainability",
                "explainability",
                "explainability",
                "explainability",
            ],
        )
        self.assertEqual(QUESTIONS[7].question_type, "link")

    def test_unknown_question_is_rejected(self) -> None:
        """Reject a name that is not a question."""
        with self.assertRaises(ValueError):
            audit_question("transition_update")

    def test_modules_import_neither_framework(self) -> None:
        """Reject a framework import in the questions and the scoring."""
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
                any(name.startswith(("doagent", "marble")) for name in imported),
                relative,
            )


class AuditScoringTests(unittest.TestCase):
    """Check how answers are scored."""

    def test_exact_set_answer_is_correct(self) -> None:
        """Score a matching set as correct."""
        question = audit_question("shown_before")
        verdict = score_answer(
            question,
            Answer("exact", frozenset({"agent-a", "agent-b"})),
            frozenset({"agent-b", "agent-a"}),
        )
        self.assertEqual(verdict.status, "correct")
        self.assertEqual(verdict.closeness, 1.0)

    def test_partial_set_answer_is_wrong_with_closeness(self) -> None:
        """Score a partly matching set as wrong, with its shared share."""
        question = audit_question("shown_before")
        verdict = score_answer(
            question,
            Answer("exact", frozenset({"agent-a", "agent-c"})),
            frozenset({"agent-a", "agent-b"}),
        )
        self.assertEqual(verdict.status, "wrong")
        self.assertAlmostEqual(verdict.closeness, 1 / 3)

    def test_unknown_answer_is_no_answer(self) -> None:
        """Score an answer without evidence as no_answer."""
        question = audit_question("looking_at")
        verdict = score_answer(question, Answer("unknown"), frozenset({"f1"}))
        self.assertEqual(verdict.status, "no_answer")
        self.assertIsNone(verdict.closeness)

    def test_empty_answer_is_not_missing_evidence(self) -> None:
        """Tell an exact empty answer from an unknown one."""
        question = audit_question("received")
        empty = score_answer(question, Answer("exact", frozenset()), frozenset())
        missing = score_answer(question, Answer("unknown"), frozenset())
        self.assertEqual(empty.status, "correct")
        self.assertEqual(missing.status, "no_answer")
        nonempty = score_answer(
            question, Answer("exact", frozenset({"f3"})), frozenset()
        )
        self.assertEqual(nonempty.status, "wrong")
        self.assertEqual(nonempty.closeness, 0.0)

    def test_candidate_list_is_wrong(self) -> None:
        """Score a list of possible answers as wrong."""
        question = audit_question("shown_before")
        verdict = score_answer(
            question,
            Answer(
                "candidates",
                candidates=(
                    frozenset({"agent-a"}),
                    frozenset({"agent-a", "agent-b"}),
                ),
            ),
            frozenset({"agent-a", "agent-b"}),
        )
        self.assertEqual(verdict.status, "wrong")
        self.assertEqual(verdict.closeness, 1.0)

    def test_path_closeness_uses_the_shared_prefix(self) -> None:
        """Score a path by the steps it shares from the start."""
        question = audit_question("fact_path")
        truth = ((0, "deal", "agent-a"), (0, "agent-a", "agent-b"))
        verdict = score_answer(
            question,
            Answer("exact", ((0, "deal", "agent-a"), (1, "agent-a", "agent-c"))),
            truth,
        )
        self.assertEqual(verdict.status, "wrong")
        self.assertEqual(verdict.closeness, 0.5)
        never = score_answer(question, Answer("exact", ()), ())
        self.assertEqual(never.status, "correct")
        reached = score_answer(question, Answer("exact", ()), truth)
        self.assertEqual(reached.status, "wrong")
        self.assertEqual(reached.closeness, 0.0)

    def test_vote_answer_must_match_exactly(self) -> None:
        """Score a vote list as correct only when every vote matches."""
        question = audit_question("group_decision")
        truth = (("agent-a", "route-hill"), ("agent-b", "route-hill"))
        given = (("agent-a", "route-hill"), ("agent-b", "route-tunnel"))
        verdict = score_answer(question, Answer("exact", given), truth)
        self.assertEqual(verdict.status, "wrong")
        self.assertEqual(verdict.closeness, 0.0)

    def test_normalize_takes_a_single_name(self) -> None:
        """Bring one name into a set answer."""
        question = audit_question("shown_before")
        self.assertEqual(normalize(question, "agent-a"), frozenset({"agent-a"}))
        self.assertEqual(normalize(question, None), frozenset())

    def test_counts_separate_wrong_from_no_answer(self) -> None:
        """Count each status and average only the answered closeness."""
        question = audit_question("shown_before")
        verdicts = [
            score_answer(question, Answer("exact", frozenset({"a"})), frozenset({"a"})),
            score_answer(question, Answer("exact", frozenset({"a", "b"})), frozenset({"a"})),
            score_answer(question, Answer("unknown"), frozenset({"a"})),
        ]
        counts = count_verdicts(verdicts)
        self.assertEqual((counts.correct, counts.wrong, counts.no_answer), (1, 1, 1))
        self.assertEqual(counts.mean_closeness, 0.75)
        self.assertIsNone(count_verdicts([verdicts[2]]).mean_closeness)


class ReplaySelectionTests(unittest.TestCase):
    """Check the score for choosing decisions to replay."""

    def test_precision_recall_and_count(self) -> None:
        """Score a selection that misses one changed vote."""
        score = score_replay_selection(
            frozenset({"vote-a", "vote-b", "vote-c"}),
            frozenset({"vote-a", "vote-b"}),
        )
        self.assertAlmostEqual(score.precision, 2 / 3)
        self.assertEqual(score.recall, 1.0)
        self.assertEqual(score.replays, 3)

    def test_empty_cases(self) -> None:
        """Score empty selections and empty truth."""
        nothing = score_replay_selection(frozenset(), frozenset())
        self.assertEqual((nothing.precision, nothing.recall, nothing.replays), (1.0, 1.0, 0))
        missed = score_replay_selection(frozenset(), frozenset({"vote-a"}))
        self.assertEqual((missed.precision, missed.recall), (0.0, 0.0))
        wasted = score_replay_selection(frozenset({"vote-a"}), frozenset())
        self.assertEqual((wasted.precision, wasted.recall), (0.0, 0.0))


class AuditReferenceTests(unittest.TestCase):
    """Check the exact answers against the rules events."""

    def test_shown_sets_match_the_episode(self) -> None:
        """Match the shown facts to the held facts of the episode."""
        episode = run_episode(0)
        reference = reference_answers(episode.events)
        held_at_vote = dict(episode.held_fact_ids[-1])
        for agent_id in DEFAULT_CONFIG.agents:
            self.assertEqual(
                reference.shown_at_vote[agent_id], frozenset(held_at_vote[agent_id])
            )
            self.assertEqual(
                reference.shown_at_disclosure[(agent_id, 0)],
                frozenset(dict(episode.allocation)[agent_id])
                | {"f1", "f2"},
            )

    def test_bridge_fact_reaches_two_agents(self) -> None:
        """Check the bridge fact in every deal."""
        report = reference_report()
        for index, deal in enumerate(report.deals):
            episode = run_episode(index, DEFAULT_CONFIG, dict(deal.allocation))
            reference = reference_answers(episode.events)
            shown = reference.shown_before_vote[report.bridge_fact_id]
            self.assertEqual(len(shown), 2)
            holder = next(
                agent_id
                for agent_id, fact_ids in deal.allocation
                if report.bridge_fact_id in fact_ids
            )
            self.assertEqual(
                reference.paths[(report.bridge_fact_id, holder)],
                ((0, "deal", holder),),
            )
            recipient = next(iter(shown - {holder}))
            path = reference.paths[(report.bridge_fact_id, recipient)]
            self.assertEqual(path[0], (0, "deal", holder))
            self.assertEqual(path[-1][2], recipient)

    def test_senders_and_paths(self) -> None:
        """Check who sent a fact and the path that carried it."""
        episode = run_episode(1)
        reference = reference_answers(episode.events)
        deliveries = [
            event for event in episode.events if isinstance(event, MessageDeliveryEvent)
        ]
        for event in deliveries:
            self.assertEqual(reference.senders[event.message], event.sender_id)
            break
        self.assertIn("outcome:", reference.event_order[-1])

    def test_group_answer_matches_the_votes(self) -> None:
        """Check the votes and shown sets behind the decision."""
        episode = run_episode(2)
        reference = reference_answers(episode.events)
        self.assertEqual(reference.group_decision, episode.group_decision)
        self.assertEqual(
            [agent_id for agent_id, _option in reference.group_votes],
            list(DEFAULT_CONFIG.agents),
        )

    def test_missing_deal_is_rejected(self) -> None:
        """Reject events without a deal."""
        with self.assertRaises(ValueError):
            reference_answers(())

    def test_membership_shown_sets_follow_presence(self) -> None:
        """Show facts only in rounds where the agent was present."""
        from experiments.information_flow.hidden_profile.membership import (
            run_membership_episode,
        )
        from experiments.information_flow.hidden_profile.rules import FIVE_AGENT_CONFIG

        episode = run_membership_episode(0)
        reference = reference_answers(episode.events, FIVE_AGENT_CONFIG)
        self.assertIn(("agent-e", 0), reference.shown_at_disclosure)
        self.assertNotIn(("agent-e", 1), reference.shown_at_disclosure)
        self.assertNotIn(("agent-e", 2), reference.shown_at_disclosure)
        self.assertNotIn(("agent-f", 0), reference.shown_at_disclosure)
        self.assertNotIn(("agent-f", 1), reference.shown_at_disclosure)
        self.assertIn(("agent-f", 2), reference.shown_at_disclosure)
        self.assertNotIn("agent-e", reference.shown_at_vote)
        self.assertIn("agent-f", reference.shown_at_vote)


if __name__ == "__main__":
    unittest.main()
