"""Verify the offline games, evidence boundaries and North Hill exposure readings."""

import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from experiments.information_flow.hiddenbench import exposure
from experiments.information_flow.hiddenbench.cases import DATA, PLAYERS, fact_texts, load_cases
from experiments.information_flow.hiddenbench.game import play, scripted_reply
from experiments.runners.hiddenbench_pilot import run_offline
from tests.shown_lists import write_full_lists


class PilotCasesTest(unittest.TestCase):
    def test_pinned_deals_and_original_packets(self):
        source = {r["id"]: r for r in json.loads(DATA.read_text(encoding="utf-8"))}
        cases = load_cases()
        self.assertEqual([c.source_id for c in cases], [2, 31, 5])
        self.assertEqual([c.correct_answer for c in cases], ["North Hill", "Gamma Lake", "Roberts"])
        for case in cases:
            row = source[case.source_id]
            self.assertEqual(case.deal.packets, tuple(row["hidden_information"]))
            self.assertEqual(case.deal.shared, tuple(row["shared_information"]))
            self.assertEqual(case.deal.options, tuple(row["possible_answers"]))

    def test_hiring_facts_keep_their_candidate_and_original_owner(self):
        case = load_cases()[2]
        run = play(case.deal)
        claims = [r for r in run.records if r["kind"] == "fact"
                  and "raising" in r["payload"]["text"] and "building campaign" in r["payload"]["text"]]
        self.assertEqual([r["audience"] for r in claims], [["p1"], ["p3"]])
        self.assertTrue(all(r["payload"]["text"].startswith("Stevens' information:") for r in claims))
        self.assertNotEqual(claims[0]["payload"]["text"], claims[1]["payload"]["text"])

    def test_missing_duplicate_malformed_and_modified_cases(self):
        rows = json.loads(DATA.read_text(encoding="utf-8"))
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "benchmark.json"
            for bad in (rows[1:], rows + [rows[0]], [dict(rows[0], hidden_information=["one"]), *rows[1:]],
                        [dict(rows[0], correct_answer="invalid"), *rows[1:]],
                        [dict(rows[0], description="Edited task"), *rows[1:]]):
                with self.subTest(case=bad[0]["id"], length=len(bad)):
                    path.write_text(json.dumps(bad), encoding="utf-8")
                    with self.assertRaises(ValueError):
                        load_cases(path)
            path.write_text(json.dumps([{"id": 100}, *reversed(rows)]), encoding="utf-8")
            self.assertEqual(load_cases(path), load_cases())


class PilotGameTest(unittest.TestCase):
    def test_all_games_use_only_allowed_facts_and_messages(self):
        for case in load_cases():
            with self.subTest(case=case.label):
                actual = []

                def caller(prompt):
                    output = scripted_reply(prompt)
                    actual.append((prompt, output))
                    return output

                run = play(case.deal, rounds=2, reply=caller)
                self.assertEqual(actual, [(c["prompt"], c["output"]) for c in run.calls])
                self.assertEqual([c["speaker"] for c in run.calls], list(PLAYERS) * 4)
                self.assertEqual([c["turn"] for c in run.calls], list(range(1, 17)))
                shared = [text for packet in case.deal.shared for text in fact_texts(packet)]
                transcript = []
                for call in run.calls:
                    view = json.loads(call["prompt"])
                    p = call["speaker"]
                    self.assertEqual(view["facts"], shared + list(fact_texts(case.deal.packets[PLAYERS.index(p)])))
                    self.assertEqual(view["description"], case.deal.description)
                    self.assertEqual(view["options"], list(case.deal.options))
                    self.assertEqual(view["messages"], transcript)
                    self.assertNotIn(case.name, call["prompt"])
                    if call["phase"] == "discussion":
                        transcript.append({"speaker": p, "text": call["output"]})
                    else:
                        self.assertIn(call["output"], case.deal.options)
                decisions = [r for r in run.records if r["kind"] == "agent_update"]
                self.assertEqual(len(decisions), 16)
                self.assertTrue(all(r["audience"] == [r["actor"]] for r in decisions))
                self.assertEqual(sum(r["kind"] == "message" for r in run.records), 8)
                self.assertEqual(sum(e["kind"] == "vote" for e in run.events), 8)

    def test_shown_before_the_vote_not_just_available_somewhere(self):
        run = play(load_cases()[0].deal)
        p1, p2 = (json.loads(c["prompt"]) for c in run.calls[-4:-2])
        self.assertIn(exposure.RIVER, p1["facts"])
        self.assertNotIn(exposure.DAM, p1["facts"] + [m["text"] for m in p1["messages"]])
        self.assertIn(exposure.DAM, p2["facts"])
        self.assertIn(exposure.RIVER, [m["text"] for m in p2["messages"]])
        run.events.append({"kind": "speech", "recipients": list(PLAYERS), "text": exposure.DAM})
        run.records.append({"id": "late", "kind": "message", "payload": {"text": exposure.DAM}})
        run.calls.append({"phase": "discussion", "speaker": "p2", "output": exposure.DAM})
        for phase, expected in (("pre", []), ("post", ["p2"])):
            self.assertEqual(exposure.from_events(run.events, phase), expected)
            self.assertEqual(exposure.from_calls(run.calls, phase), expected)
            self.assertEqual(exposure.from_records(run.records, phase), expected)

    def test_three_audits_use_independent_inputs(self):
        run = play(load_cases()[0].deal)
        damaged = deepcopy(run.records)
        write_full_lists(damaged)
        river_message = next(r["id"] for r in damaged if r["kind"] == "message"
                             and r["payload"]["text"] == exposure.RIVER)
        vote = next(r for r in damaged if r["kind"] == "agent_update" and r["actor"] == "p2"
                    and r["payload"]["decision"]["response"]["phase"] == "post")
        vote["provenance"]["derived_from"].remove(river_message)
        self.assertEqual(exposure.from_records(damaged), [])
        self.assertEqual(exposure.from_calls(run.calls), ["p2"])
        call = next(c for c in run.calls if c["speaker"] == "p2" and c["phase"] == "post")
        view = json.loads(call["prompt"])
        view["messages"] = []
        call["prompt"] = json.dumps(view)
        self.assertEqual(exposure.from_calls(run.calls), [])
        self.assertEqual(exposure.from_events(run.events), ["p2"])
        self.assertEqual(exposure.from_records(run.records), ["p2"])

    def test_invalid_vote_and_rounds(self):
        deal = load_cases()[0].deal
        with self.assertRaisesRegex(ValueError, "listed option"):
            play(deal, reply=lambda prompt: "not an option")
        for rounds in (True, 0, -1):
            with self.assertRaises(ValueError):
                play(deal, rounds=rounds)


class OfflineRunnerTest(unittest.TestCase):
    def test_separate_artifacts_and_repeatable_script(self):
        with TemporaryDirectory() as tmp:
            first = run_offline(Path(tmp))
            second = run_offline(Path(tmp))
            self.assertNotEqual(first, second)
            weather = json.loads(DATA.read_text(encoding="utf-8"))[1]
            for case in load_cases():
                filename = case.label + ".json"
                for folder in ("records", "traces"):
                    evidence = (first / folder / filename).read_text(encoding="utf-8")
                    self.assertNotIn(case.name, evidence)
                    self.assertNotIn('"correct_answer"', evidence)
                    self.assertNotIn(weather["rationale"], evidence)
                for folder in ("traces", "evaluator"):
                    self.assertEqual((first / folder / filename).read_bytes(),
                                     (second / folder / filename).read_bytes())
                reference = json.loads((first / "evaluator" / filename).read_text(encoding="utf-8"))
                self.assertEqual(reference["correct_answer"], case.correct_answer)
                if case.source_id == 2:
                    self.assertEqual(reference["bridge_exposure"]["post"],
                                     {"reference": ["p2"], "records": ["p2"], "traces": ["p2"]})

    def test_failure_after_one_game_publishes_no_partial_run(self):
        deal = load_cases()[0].deal
        with TemporaryDirectory() as tmp, patch(
            "experiments.runners.hiddenbench_pilot.play",
            side_effect=[play(deal), ValueError("unusable vote")],
        ):
            with self.assertRaisesRegex(ValueError, "unusable vote"):
                run_offline(Path(tmp))
            self.assertEqual(list(Path(tmp).iterdir()), [])
