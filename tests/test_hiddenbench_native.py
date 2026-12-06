"""Exercise the published result format with synthetic games and no model calls."""

import hashlib
import json
import random
import unittest
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments.information_flow.hiddenbench import native_comparison
from experiments.information_flow.hiddenbench.cases import DATA, PLAYERS, REVISION, load_cases


def _game(case, seed, rounds, correct):
    """Build a synthetic fixture shaped like a run_scenario result."""
    rng = random.Random(seed)
    packets = list(case.deal.packets)
    rng.shuffle(packets)
    rng.sample(range(4), 4)
    people = [f"Person {n}" for n in range(1, 5)]
    assignments = []
    for who, packet in zip(people, packets):
        facts = [*case.deal.shared, packet]
        rng.shuffle(facts)
        assignments.append({"agent": who, "is_special": True, "visible_facts": facts,
                            "assigned_hidden_information": [packet]})
    wrong = next(opt for opt in case.deal.options if opt != case.correct_answer)
    votes = [{"agent": who, "vote": case.correct_answer if i < correct else wrong,
              "rationale": "Synthetic rationale."} for i, who in enumerate(people)]
    discussion = []
    transcript = []
    for number in range(1, rounds + 1):
        messages = [{"agent": who, "prompt": "Synthetic prompt.", "response": "Synthetic reply."}
                    for who in people]
        transcript.extend({"round": number, "agent": row["agent"], "response": row["response"]}
                          for row in messages)
        discussion.append({"round": number, "messages": messages, "votes": votes if number == rounds else []})
    return {
        "task_id": case.source_id, "scenario": case.name, "profile": "hidden", "model": "fixture/1.0",
        "num_agents": 4, "num_special": 4, "correct_answer": case.correct_answer,
        "possible_answers": list(case.deal.options), "fact_assignments": assignments,
        "initial_votes": votes, "rounds": discussion, "discussion_transcript": transcript,
        "final_votes": votes, "majority_vote": Counter(v["vote"] for v in votes).most_common(1)[0][0],
        "timestamp": "2026-01-01T00:00:00+00:00", "seed": seed,
    }


class NativeComparisonTest(unittest.TestCase):
    """Check that the importer uses game evidence instead of summary scores."""

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "native.json"
        self.receipt = self.path.with_suffix(".receipt.json")
        self.cases = load_cases()
        self.games = []
        self.runs = []
        for i, case in enumerate(self.cases):
            self.runs.extend(_game(case, 7 + 10_000 * i + j, 2, 2 + j) for j in range(2))
            self.games.append({
                "mode": "live", "source_id": case.source_id, "game_id": "test-run",
                "dataset_revision": REVISION, "profile": "hidden", "rounds": 2, "model": "fixture/1.0",
                "base_url": "https://example.invalid/v1", "temperature": 0.0,
                "post_votes": dict.fromkeys(PLAYERS, case.correct_answer),
            })
        self.output = {
            "metadata": {"benchmark": "HiddenBench", "model": "fixture/1.0", "profile": "hidden",
                         "seed": 7, "rounds": 2, "duplications": 2, "created_at": "2026-01-01T00:00:00+00:00"},
            "runs": self.runs,
        }
        self.info = {
            "repository": native_comparison.HARNESS_REPO, "revision": native_comparison.HARNESS_REVISION, "dataset_revision": REVISION,
            "benchmark_sha256": hashlib.sha256(DATA.read_bytes()).hexdigest(), "profile": "hidden",
            "model": "fixture/1.0", "rounds": 2, "duplications": 2, "seed": 7, "provider": "openai-compatible",
            "base_url": "https://example.invalid/v1", "temperature": 0, "extra_prompt": "", "special_agent_ratio": 1,
        }
        self.save()

    def save(self):
        """Bind the synthetic receipt to the current fixture bytes."""
        self.path.write_text(json.dumps(self.output), encoding="utf-8")
        self.info["output_sha256"] = hashlib.sha256(self.path.read_bytes()).hexdigest()
        self.receipt.write_text(json.dumps(self.info), encoding="utf-8")

    def compare(self):
        """Compare fixture games through the public entry point."""
        return native_comparison.compare_native(self.path, self.games)

    def test_import_counts_games_and_uses_strict_majority(self):
        report = self.compare()
        self.assertEqual([r["source_id"] for r in report["cases"]], [2, 31, 5])
        first = report["cases"][0]
        self.assertEqual(first["native"]["game_count"], 2)
        self.assertEqual(first["native"]["vote_count"], 8)
        self.assertEqual(first["native"]["post_individual_accuracy"], 5 / 8)
        self.assertEqual(first["native"]["post_majority_accuracy"], 1 / 2)
        self.assertEqual(first["local"]["game_count"], 1)
        self.assertEqual(first["local_minus_native"], {"post_individual_accuracy": 3 / 8,
                                                        "post_majority_accuracy": 1 / 2})
        self.assertEqual(first["native"]["games"][0]["post_votes"]["Person 1"], self.cases[0].correct_answer)
        self.assertEqual(first["native"]["games"][0]["runs_index"], 0)
        self.assertEqual(first["native"]["games"][1]["seed"], 8)
        self.assertEqual(report["provenance"]["output_sha256"], self.info["output_sha256"])

    def test_cli_matches_api(self):
        local = self.path.with_name("local.json")
        local.write_text(json.dumps(self.games), encoding="utf-8")
        out = StringIO()
        with redirect_stdout(out):
            native_comparison.main([str(self.path), str(local)])
        self.assertEqual(json.loads(out.getvalue()), self.compare())

    def test_local_conditions_and_game_evidence_must_match(self):
        for key, wrong in (
            ("model", "fixture"), ("base_url", "https://other.invalid"), ("temperature", None),
            ("temperature", False), ("mode", "scripted"), ("profile", "full"), ("rounds", 1),
            ("dataset_revision", "main"), ("source_id", "2"), ("game_id", ""),
            ("post_votes", {"p1": "North Hill"}), ("post_votes", dict.fromkeys(PLAYERS, "fabricated")),
        ):
            with self.subTest(key=key, wrong=wrong):
                row = self.games[0] | {key: wrong}
                with self.assertRaises(ValueError):
                    native_comparison.compare_native(self.path, [row, *self.games[1:]])
        for invalid in (self.games[1:], self.games + [self.games[0]], [{"accuracy": 1.0}], []):
            with self.assertRaises(ValueError):
                native_comparison.compare_native(self.path, invalid)

    def test_receipt_must_be_present_pinned_and_match_bytes(self):
        self.path.write_bytes(self.path.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "output_sha256"):
            self.compare()
        self.save()
        for key, other in (("revision", "main"), ("repository", "local clone"), ("dataset_revision", "latest"),
                           ("benchmark_sha256", "0" * 64), ("extra_prompt", "Read all facts aloud.")):
            self.receipt.write_text(json.dumps(self.info | {key: other}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, key):
                self.compare()
        self.receipt.unlink()
        with self.assertRaises(FileNotFoundError):
            self.compare()

    def test_reject_legacy_summary_or_copied_runs(self):
        for bad in ({"conditions": [self.runs]}, {"average_accuracy": 1.0},
                    self.output | {"runs": self.runs[:-1]},
                    self.output | {"runs": [self.runs[1], *self.runs[1:]]},
                    self.output | {"metadata": self.output["metadata"] | {"model": "fixture"}}):
            previous = self.output
            self.output = bad
            self.save()
            with self.assertRaises(ValueError):
                self.compare()
            self.output = previous

    def test_reject_contradictory_game_evidence_even_with_matching_hash(self):
        for field, value in (
            ("task_id", 31), ("model", "other/1.0"), ("profile", "full"), ("scenario", "wrong"),
            ("possible_answers", ["X"]), ("correct_answer", "X"), ("num_agents", 3), ("rounds", []),
            ("discussion_transcript", []), ("initial_votes", []), ("fact_assignments", []), ("timestamp", None),
            ("final_votes", [self.runs[0]["final_votes"][0]] * 4),
            ("final_votes", self.runs[1]["final_votes"]),
        ):
            with self.subTest(field=field):
                previous = self.runs[0]
                self.runs[0] = previous | {field: value}
                self.save()
                with self.assertRaises(ValueError):
                    self.compare()
                self.runs[0] = previous
        self.runs[0]["fact_assignments"][0]["visible_facts"].append("An extra fact.")
        self.save()
        with self.assertRaisesRegex(ValueError, "visible facts"):
            self.compare()

    def test_subset_uses_exact_input_and_cannot_relabel_modified_case(self):
        benchmark = self.path.with_name("subset.json")
        row = json.loads(DATA.read_text(encoding="utf-8"))[0]
        self.output["runs"] = self.runs[:2]
        for changed in (False, True):
            if changed:
                row["description"] += " Extra instruction."
            benchmark.write_text(json.dumps([row]), encoding="utf-8")
            self.info["benchmark_sha256"] = hashlib.sha256(benchmark.read_bytes()).hexdigest()
            self.save()
            if changed:
                with self.assertRaisesRegex(ValueError, "pinned"):
                    native_comparison.compare_native(self.path, self.games[:1], benchmark=benchmark)
            else:
                result = native_comparison.compare_native(self.path, self.games[:1], benchmark=benchmark)
                self.assertEqual([r["source_id"] for r in result["cases"]], [2])
