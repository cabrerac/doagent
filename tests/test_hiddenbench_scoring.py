"""Check paired game audits using captured prompts, store links and independent human labels."""

import json
import unittest
from copy import deepcopy
from dataclasses import replace

from experiments.information_flow.hiddenbench.cases import PLAYERS, load_cases
from experiments.information_flow.hiddenbench.exposure import DAM, RIVER
from experiments.information_flow.hiddenbench.game import play, scripted_reply
from experiments.information_flow.hiddenbench.scoring import (
    JUDGE_CALLS_PER_GAME, annotation_sheet, audit_questions, score_game,
)
from tests.shown_lists import write_full_lists


def _abstain(prompt):
    return '{"kind":"unknown"}'


def _labels(case, run, by_turn):
    return {row["id"]: by_turn.get(row["turn"], []) for row in annotation_sheet(case, run)["rows"]}


def _judgement(value):
    return json.dumps({"kind": "exact", "value": value})


class AuditTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.north, cls.weather, cls.hiring = load_cases()

    def test_exact_fake_judge_ties_query_on_independently_reviewed_run(self):
        case = self.north
        run = play(case.deal)
        expected = {"held": {"river": ["p1"], "dam": ["p2"]},
                    "stated": {"river": ["1:p1"], "dam": []},
                    "shown_pre": [], "shown_post": ["p2"],
                    "votes_pre": dict.fromkeys(PLAYERS, "West City"),
                    "votes_post": dict.fromkeys(PLAYERS, "West City")}
        answers = {q: expected[k] for k, q in audit_questions(case).items()}
        seen = {"records": [], "traces": []}

        def judge(prompt):
            lines = prompt.split("\n", 3)
            reading = lines[0].removeprefix("Reading: ")
            question = lines[1].removeprefix("Question: ")
            seen[reading].append(question)
            return _judgement(answers[question])

        result = score_game(case, run, judge, human_labels=_labels(case, run, {"1:p1": ["river"]}))
        json.dumps(result, allow_nan=False)
        self.assertEqual(seen["traces"], seen["records"])
        self.assertEqual(sum(map(len, seen.values())), JUDGE_CALLS_PER_GAME)
        for key, outcome in result["questions"].items():
            with self.subTest(question=key):
                self.assertEqual(outcome["reference"]["value"], expected[key])
                self.assertEqual(outcome["comparison"], "tie")
                for reading in outcome["readings"].values():
                    self.assertIs(reading["correct"], True)
                    self.assertGreaterEqual(reading["seconds"], 0)
        self.assertEqual(result["accuracy"]["trace_code"]["scorable"], 2)
        self.assertEqual(result["accuracy"]["record_judge"]["correct"], 6)
        self.assertEqual(result["vote_outcomes"]["post"]["wrong_vote_focal_exposure"]["p2"],
                         "wrong_despite_focal_exposure")

    def test_unreviewed_speech_and_bad_judge_outputs_do_not_become_exact(self):
        case = self.north
        run = play(case.deal)
        responses = iter(['{"kind":"candidates","candidates":["p1","p2"]}', "not JSON"] +
                         ['{"kind":"unknown"}'] * 10)
        report = score_game(case, run, lambda _: next(responses))
        questions = report["questions"]
        self.assertIs(questions["held"]["readings"]["trace_judge"]["correct"], False)
        self.assertEqual(questions["held"]["readings"]["record_judge"]["answer"]["kind"], "invalid")
        for key in ("stated", "shown_post"):
            self.assertEqual(questions[key]["comparison"], "insufficient_evidence")
            self.assertEqual(questions[key]["reference"]["kind"], "unknown")
            self.assertTrue(all(r["correct"] is None for r in questions[key]["readings"].values()))
        self.assertEqual(questions["shown_pre"]["reference"]["value"], [])
        self.assertIsNone(report["shown_by_claim"]["post"]["p3"]["river"])
        self.assertIs(report["shown_by_claim"]["post"]["p2"]["dam"], True)
        self.assertEqual(report["accuracy"]["trace_judge"]["scorable"], 4)
        self.assertEqual(report["accuracy"]["trace_judge"]["correct"], 0)
        judge_pair, *_, code_pair = report["paired_accuracy"]
        self.assertEqual(judge_pair["accuracy_result"], "tie")
        self.assertEqual(judge_pair["correct"], {"record_judge": 0, "trace_judge": 0})
        self.assertEqual(code_pair["scorable"], 1)
        self.assertIsNone(report["mention_scores"]["precision"])
        self.assertIsNone(report["mention_scores"]["recall"])

    def test_key_uses_reviewed_paraphrases_not_the_query_predictions(self):
        case = self.north
        messages = {"p1": "At the western crossing there's almost no clearance over the water.",
                    "p2": "A rumor was denied by our source.", "p3": DAM, "p4": "No news."}

        def reply(prompt):
            view = json.loads(prompt)
            return messages[view["player"]] if view["phase"] == "discussion" else "East Town"

        run = play(case.deal, reply=reply)
        labels = _labels(case, run, {"1:p1": ["river"], "1:p3": ["dam"]})
        report = score_game(case, run, _abstain, human_labels=labels)
        expected = report["questions"]["shown_post"]
        self.assertEqual(expected["reference"]["value"], list(PLAYERS))
        for view in ("record_query", "trace_code"):
            self.assertEqual(expected["readings"][view]["answer"]["value"], ["p1"])
            self.assertIs(expected["readings"][view]["correct"], False)
        self.assertEqual(report["mention_scores"]["false_negative"], 1)
        self.assertEqual(report["mention_scores"]["true_positive"], 1)
        self.assertEqual(report["mention_scores"]["precision"], 1.0)
        self.assertEqual(report["mention_scores"]["recall"], 0.5)
        partial = {next(iter(labels)): ["river"]}
        sampled = score_game(case, run, _abstain, human_labels=partial)
        self.assertEqual(sampled["mention_scores"]["reviewed_utterances"], 1)
        self.assertEqual(sampled["mention_scores"]["false_negative"], 1)
        self.assertEqual(sampled["questions"]["shown_post"]["reference"]["kind"], "unknown")
        self.assertTrue(all("predicted" not in row for row in annotation_sheet(case, run)["rows"]))

    def test_stale_annotation_and_unknown_claim_are_rejected_before_judging(self):
        case = self.north
        run = play(case.deal)
        row = annotation_sheet(case, run)["rows"][0]
        for invalid in ({"other": []}, {row["id"]: "river"}, {row["id"]: ["wind"]}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                score_game(case, run, self.fail, human_labels=invalid)

    def test_ledger_delivery_trace_prompt_and_record_links_are_independent(self):
        case = self.north
        run = play(case.deal)
        labels = _labels(case, run, {"1:p1": ["river"]})
        vote = next(r for r in run.records if r["kind"] == "agent_update" and r["actor"] == "p2"
                    and r["payload"]["decision"]["response"]["phase"] == "post")
        river = next(r["id"] for r in run.records if r["kind"] == "message" and r["payload"]["text"] == RIVER)
        write_full_lists(run.records)
        vote["provenance"]["derived_from"].remove(river)
        result = score_game(case, run, _abstain, human_labels=labels)["questions"]["shown_post"]
        self.assertEqual(result["reference"]["value"], ["p2"])
        self.assertIs(result["readings"]["record_query"]["correct"], False)
        self.assertIs(result["readings"]["trace_code"]["correct"], True)
        vote["provenance"]["derived_from"].append(river)
        call = next(c for c in run.calls if c["speaker"] == "p2" and c["phase"] == "post")
        prompt = json.loads(call["prompt"])
        prompt["messages"] = []
        call["prompt"] = json.dumps(prompt)
        result = score_game(case, run, _abstain, human_labels=labels)["questions"]["shown_post"]
        self.assertIs(result["readings"]["trace_code"]["correct"], False)
        self.assertIs(result["readings"]["record_query"]["correct"], True)
        vote["provenance"] = {}
        result = score_game(case, run, _abstain, human_labels=labels)["questions"]["shown_post"]
        self.assertEqual(result["readings"]["record_query"]["answer"]["kind"], "unknown")
        self.assertEqual(result["reference"]["value"], ["p2"])

    def test_copied_request_records_stay_readable(self):
        case = self.north
        run = play(case.deal)
        labels = _labels(case, run, {"1:p1": ["river"]})
        write_full_lists(run.records)
        by_id = {record["id"]: record for record in run.records}
        for record in run.records:
            if record["kind"] != "agent_update":
                continue
            shown = [
                by_id[record_id]
                for record_id in record["provenance"]["derived_from"]
            ]
            record["payload"]["decision"]["request"]["inputs"] = {"records": shown}
            record["payload"]["local_knowledge"] = {"records": shown}
        result = score_game(case, run, _abstain, human_labels=labels)
        self.assertEqual(result["questions"]["held"]["readings"]["record_query"]["answer"]["kind"], "exact")

    def test_case_metadata_replay_votes_and_evaluator_answers_stay_out_of_both_prompts(self):
        case = replace(self.weather, name="DO_NOT_DISCLOSE_METADATA")
        reason = "This is my original private reason."

        def reply(prompt):
            view = json.loads(prompt)
            if view["phase"] == "discussion":
                return scripted_reply(prompt)
            return json.dumps({"option": view["options"][0], "reason": reason})

        run = play(case.deal, instructed=True, reply=reply)
        run.events[0].update(key="secret-key", replay="EXTRA_REPLAY")
        run.calls[0].update(option="DERIVED_OPTION", reason="DERIVED_REASON", correct_answer="EXTRA_KEY")
        run.records.extend([
            {"id": "repeat-id", "kind": "decision_repeat", "payload": {"response": "EXTRA_REPLAY"}},
            {"id": "added-fact", "kind": "fact", "payload": {"text": "PRIVATE_REPLAY_FACT"}},
        ])
        for r in run.records:
            if r["kind"] == "agent_update":
                r["payload"]["decision"]["response"]["vote_label"] = "DERIVED_VOTE_LABEL"
                r["payload"]["decision"]["request"]["metadata"] = "EXTRA_KEY"
        prompts = []

        def judge(prompt):
            prompts.append(prompt)
            return _abstain(prompt)

        score_game(case, run, judge)
        for prompt in prompts:
            for secret in (case.name, "secret-key", "EXTRA_REPLAY", "DERIVED_OPTION",
                           "DERIVED_REASON", "EXTRA_KEY", "DERIVED_VOTE_LABEL", "PRIVATE_REPLAY_FACT",
                           "correct_answer", "benchmark", run.records[0]["id"]):
                self.assertNotIn(secret, prompt)
            self.assertIn(reason, prompt)
            self.assertIn(case.correct_answer, prompt)
        trace = json.loads(prompts[0].split("Evidence:\n")[1])
        self.assertEqual([r["prompt"] for r in trace], [c["prompt"] for c in run.calls])
        self.assertEqual([r["output"] for r in trace], [c["output"] for c in run.calls])
        self.assertNotIn("shown", trace[0])
        records = json.loads(prompts[1].split("Evidence:\n")[1])
        self.assertTrue(any("shown" in r for r in records))
        self.assertTrue(all("prompt" not in r and "request" not in r for r in records))

    def test_judge_inputs_do_not_change_when_only_the_answer_key_changes(self):
        case = self.north
        run = play(case.deal)
        prompts = []

        def judge(prompt):
            prompts.append(prompt)
            return _abstain(prompt)

        report = score_game(case, run, judge)
        original = list(prompts)
        prompts.clear()
        for event in run.events:
            if event["kind"] == "vote" and event["phase"] == "post":
                event["option"] = "East Town"
        changed = score_game(replace(case, correct_answer="East Town"), run, judge,
                             human_labels=_labels(case, run, {}))
        self.assertEqual(original, prompts)
        self.assertEqual(report["vote_outcomes"]["post"]["individual_accuracy"], 0)
        self.assertEqual(changed["vote_outcomes"]["post"]["individual_accuracy"], 1)
        self.assertIs(changed["questions"]["votes_post"]["readings"]["record_query"]["correct"], False)

    def test_duplicate_replay_call_and_non_game_prompt_are_rejected_before_judging(self):
        run = play(self.north.deal)
        run.calls.append(dict(run.calls[-1], output="PRIVATE_REPLAY_RESULT"))
        with self.assertRaisesRegex(ValueError, "keep replay calls separate"):
            score_game(self.north, run, self.fail)
        run.calls.pop()
        prompt = json.loads(run.calls[0]["prompt"])
        prompt["reference"] = "SECRET"
        run.calls[0]["prompt"] = json.dumps(prompt)
        with self.assertRaisesRegex(ValueError, "original game format"):
            score_game(self.north, run, self.fail)

    def test_exposure_at_vote_time_respects_recipient_and_unlabeled_late_turn(self):
        case = self.north
        run = play(case.deal)
        speech = next(e for e in run.events if e["kind"] == "speech")
        speech["recipients"] = ["p4"]
        late = deepcopy(speech)
        late.update(text=DAM, round=2, speaker="p2", recipients=list(PLAYERS))
        run.events.append(late)
        labels = _labels(case, run, {"1:p1": ["river"]})
        labels.pop(annotation_sheet(case, run)["rows"][-1]["id"])
        result = score_game(case, run, _abstain, human_labels=labels)
        post = result["questions"]["shown_post"]
        self.assertEqual(post["reference"]["value"], [])
        self.assertIs(post["readings"]["record_query"]["correct"], False)
        self.assertIs(result["shown_by_claim"]["post"]["p4"]["river"], True)
        self.assertIs(result["shown_by_claim"]["post"]["p2"]["river"], False)
        self.assertEqual(result["questions"]["stated"]["reference"]["kind"], "unknown")

    def test_weather_and_hiring_have_different_holders_and_semantic_copies(self):
        for case, held in ((self.weather, {"instability": ["p2"], "wind": ["p4"]}),
                           (self.hiring, {"fundraising": ["p1", "p3"]})):
            with self.subTest(case=case.label):
                run = play(case.deal)
                result = score_game(case, run, _abstain)
                question = result["questions"]["held"]
                self.assertEqual(question["reference"]["value"], held)
                self.assertEqual(question["readings"]["record_query"]["answer"]["value"], held)
                expected = [] if case == self.weather else ["p1", "p3"]
                self.assertEqual(result["questions"]["shown_pre"]["reference"]["value"], expected)

    def test_strict_majority_is_not_plurality_or_individual_accuracy(self):
        def play_votes(pre, post):
            def reply(prompt):
                v = json.loads(prompt)
                if v["phase"] == "discussion":
                    return "I pass."
                return (pre if v["phase"] == "pre" else post)[PLAYERS.index(v["player"])]

            run = play(self.north.deal, reply=reply)
            return score_game(self.north, run, _abstain)["vote_outcomes"]

        north, east, west = "North Hill", "East Town", "West City"
        outcome = play_votes([north, north, east, east], [north, north, east, west])
        self.assertEqual(outcome["pre"]["majority_status"], "tie")
        self.assertEqual(outcome["post"]["majority_status"], "no_strict_majority")
        self.assertEqual(outcome["post"]["totals"], {north: 2, east: 1, west: 1})
        self.assertEqual(outcome["post"]["individual_accuracy"], 0.5)
        self.assertIsNone(outcome["post"]["strict_majority"])
        self.assertIs(outcome["post"]["strict_majority_correct"], False)
        self.assertEqual(outcome["changed_voters"], ["p4"])
        outcome = play_votes([east, east, east, east], [north, north, north, west])
        self.assertIs(outcome["post"]["strict_majority_correct"], True)
        self.assertEqual(outcome["post"]["strict_majority"], north)
        self.assertEqual(outcome["individual_accuracy_change"], 0.75)
