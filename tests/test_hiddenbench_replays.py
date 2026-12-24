"""Verify focal claim selection and controlled final votes without any external calls."""

import json
import unittest
from itertools import cycle
from unittest.mock import Mock, patch

from doagent.records import SimpleRecord, shown_ids
from experiments.information_flow.hiddenbench.cases import PLAYERS, fact_texts, load_cases
from experiments.information_flow.hiddenbench.claims import SpeechAnnotation, classify_text, match_claims
from experiments.information_flow.hiddenbench.game import play, player_session
from experiments.information_flow.hiddenbench.replays import measure_replays
from experiments.information_flow.hiddenbench.scoring import annotation_sheet
from tests.shown_lists import write_full_lists


NORTH, WEATHER, HIRING = load_cases()


def _play(case, speeches):
    def reply(prompt):
        view = json.loads(prompt)
        if view["phase"] == "discussion":
            return speeches.get(view["player"], "I have nothing to add.")
        return view["options"][0]

    return play(case.deal, reply=reply)


def _measure(case, run, policy, repeats=1, **labels):
    trace = []
    with player_session(case.deal, 1, Mock(side_effect=policy), trace) as (session, agents, _):
        for row in run.records:
            session.shared_data.write(SimpleRecord(**row))
        with patch.object(session, "repeat_decision", wraps=session.repeat_decision) as repeat:
            report = measure_replays(case, session, agents, repeats, **labels)
        stored = {r.id: r.payload for r in session.inspect("decision_repeat")}
        return report, stored, trace, repeat.call_args_list


class ClaimMatchingTests(unittest.TestCase):
    def test_only_the_target_pinned_facts_match_including_both_different_copies(self):
        expected = {
            2: {("p1", 0): "river", ("p2", 0): "dam"},
            31: {("p2", 0): "instability", ("p4", 0): "wind"},
            5: {("p1", 0): "fundraising", ("p3", 0): "fundraising"},
        }
        for case in (NORTH, WEATHER, HIRING):
            found = {}
            for player, packet in zip(PLAYERS, case.deal.packets):
                for index, text in enumerate(fact_texts(packet)):
                    label = classify_text(case.source_id, text)
                    if label["claims"]:
                        self.assertEqual(label["method"], "pinned_fact")
                        found[player, index], = label["claims"]
            self.assertEqual(found, expected[case.source_id])
            self.assertFalse(any(match_claims(case, f) for p in case.deal.shared for f in fact_texts(p)))

    def test_conservative_paraphrases_questions_and_contradictions(self):
        examples = (
            (2, "The river is inches beneath the West City bridge.", ("river",)),
            (2, "The West City bridge is barely above the water.", ("river",)),
            (2, "The water is inches above the West City bridge.", ()),
            (2, "The dam gates are about to open.", ("dam",)),
            (2, "Is the dam about to let out water?", ()),
            (2, "The dam is not releasing water shortly.", ()),
            (31, "Alpha Ridge's summit could give way under the equipment.", ("instability",)),
            (31, "Gales at Alpha Ridge will destabilise the mast.", ("wind",)),
            (31, "The Alpha Ridge summit is unstable and severe winds are coming.", ("instability", "wind")),
            (31, "The Alpha Ridge summit isn't unstable.", ()),
            (31, "If gales hit Alpha Ridge we would have to move.", ()),
            (5, "Stevens quit before the building fundraising got underway.", ("fundraising",)),
            (5, "Fundraising only started after Stevens departed.", ("fundraising",)),
            (5, "Stevens resigned after fundraising began.", ()),
            (5, "Stevens left before the campaign finished.", ()),
            (5, "Stevens quit before raising the final million dollars.", ()),
            (5, "I deny that Stevens resigned before raising any funds.", ()),
        )
        for number, text, expected in examples:
            with self.subTest(text=text):
                self.assertEqual(match_claims(number, text), expected)

    def test_review_can_add_or_reject_a_match_on_exact_full_speech(self):
        speech = "It was his successor who got the money drive going. I favor Roberts."
        labels = {speech: SpeechAnnotation(("fundraising",), bundled=True)}
        self.assertEqual(match_claims(5, speech), ())
        reviewed = classify_text(5, speech, annotations=labels)
        self.assertEqual(reviewed, {"claims": ("fundraising",), "method": "reviewed",
                                    "bundle_status": "confirmed"})
        self.assertEqual(match_claims(5, speech + " Update.", annotations=labels), ())
        other = "Alpha Ridge is unstable."
        self.assertEqual(match_claims(31, other, annotations={other: {"claims": []}}), ())
        with self.assertRaisesRegex(ValueError, "outside this case"):
            classify_text(5, speech, annotations={speech: {"claims": ["wind"]}})


class ReplayMeasurementsTests(unittest.TestCase):
    def test_weather_repeats_change_only_the_originally_shown_warning_records(self):
        run = _play(WEATHER, {})
        original_artifacts = json.dumps(vars(run), sort_keys=True)

        def replay_vote(prompt):
            facts = json.loads(prompt)["facts"]
            has_warning = any(t in facts for t in (WEATHER.deal.packets[1], WEATHER.deal.packets[3]))
            return "Gamma Lake" if has_warning else "Alpha Ridge"

        report, records, trace, calls = _measure(WEATHER, run, replay_vote, repeats=2)
        self.assertEqual(len(calls), 12)
        self.assertEqual(len(trace), 48)
        self.assertEqual(len(records), 48)
        self.assertEqual({c["phase"] for c in trace}, {"post"})
        self.assertEqual(json.dumps(vars(run), sort_keys=True), original_artifacts)
        original = {r["id"]: r for r in run.records}
        for call, row in zip(calls, report["comparisons"], strict=True):
            vote = original[row["decision_id"]]
            self.assertEqual(vote["payload"]["decision"]["response"]["phase"], "post")
            self.assertEqual(call.args[1], vote["id"])
            shown = shown_ids(vote, original.get)
            removed = {s["id"] for s in row["matched_sources"]}
            self.assertTrue(removed <= set(shown))
            self.assertEqual(call.kwargs, {"withhold": [s["id"] for s in row["matched_sources"]], "times": 2})
            for repeat_id in row["repeat_ids"]:
                repeat = records[repeat_id]
                expected = shown if repeat["variant"] == "original" else [s for s in shown if s not in removed]
                self.assertEqual(repeat["shown"], expected)
            self.assertEqual(sum(row["unchanged_counts"].values()), 2)
            self.assertEqual(sum(row["removed_counts"].values()), 2)
            self.assertEqual(row["no_op"], not removed)
            self.assertEqual(row["alpha_ridge_support"], {
                "unchanged": row["unchanged_counts"]["Alpha Ridge"], "removed": row["removed_counts"]["Alpha Ridge"],
            })
        indexed = {(r["voter"], r["condition"]): r for r in report["comparisons"]}
        for p, condition in (("p2", "instability"), ("p4", "wind")):
            self.assertEqual(indexed[p, condition]["alpha_ridge_support"], {"unchanged": 0, "removed": 2})
            self.assertEqual(indexed[p, "both"]["alpha_ridge_support"], {"unchanged": 0, "removed": 2})
        self.assertTrue(indexed["p2", "wind"]["no_op"])
        self.assertTrue(indexed["p4", "instability"]["no_op"])

    def test_hiring_withholds_every_visible_copy_and_keeps_reviewed_bundles_whole(self):
        original_copy = fact_texts(HIRING.deal.packets[0])[0]
        paraphrase = "Stevens resigned before the building campaign started."
        indirect = "The handover came first. His successor brought in the first dollar. I prefer Jones."
        denial = "It is untrue that Stevens resigned before raising any funds."
        run = _play(HIRING, dict(zip(PLAYERS, (original_copy, indirect, paraphrase, denial))))
        late = dict(next(r for r in run.records if r["kind"] == "message"), id="late")
        run.records.append(late)
        report, stored, _, _ = _measure(HIRING, run, lambda _: "Stevens",
                                         annotations={indirect: {"claims": ["fundraising"], "bundled": True}})
        self.assertEqual(len(report["comparisons"]), 4)
        for row in report["comparisons"]:
            sources = row["matched_sources"]
            private = [s for s in sources if s["kind"] == "fact"]
            self.assertEqual(len(private), int(row["voter"] in ("p1", "p3")))
            self.assertEqual([s["text"] for s in sources if s["kind"] == "message"],
                             [original_copy, indirect, paraphrase])
            self.assertEqual(row["bundle_status"], "confirmed")
            self.assertNotIn("late", [s["id"] for s in sources])
            self.assertEqual(len({s["id"] for s in sources}), len(sources))
            self.assertEqual(len(row["repeat_ids"]), 2)
            self.assertEqual(stored[row["repeat_ids"][1]]["withhold"], [s["id"] for s in sources])

    def test_turn_review_can_distinguish_identical_speech_in_different_contexts(self):
        indirect = "The weather warning applies to that location."
        run = _play(WEATHER, {"p1": indirect, "p2": indirect})
        rows = annotation_sheet(WEATHER, run)["rows"]
        labels = {rows[0]["id"]: ["wind"], rows[1]["id"]: []}
        report, _, _, _ = _measure(WEATHER, run, lambda _: "Alpha Ridge", human_labels=labels)
        matching = next(r for r in report["comparisons"] if (r["voter"], r["condition"]) == ("p1", "wind"))
        self.assertEqual([s["actor"] for s in matching["matched_sources"]], ["p1"])
        self.assertEqual(matching["bundle_status"], "possible")
        richer, _, _, _ = _measure(WEATHER, run, lambda _: "Alpha Ridge", human_labels=labels,
                                   annotations={rows[0]["id"]: SpeechAnnotation(("wind",), True)})
        self.assertEqual(next(r["bundle_status"] for r in richer["comparisons"]
                              if (r["voter"], r["condition"]) == ("p1", "wind")), "confirmed")
        with self.assertRaisesRegex(ValueError, "shown turn"):
            _measure(WEATHER, run, lambda _: self.fail("No calls on stale labels"),
                     human_labels={"changed speech": ["wind"]})

    def test_no_op_can_have_flips_even_with_identical_prompts(self):
        run = _play(HIRING, {})
        varied = cycle(("Stevens", "Jones"))
        report, _, trace, _ = _measure(HIRING, run, lambda _: next(varied))
        for row in report["comparisons"]:
            if row["voter"] in ("p2", "p4"):
                self.assertTrue(row["no_op"])
                self.assertNotEqual(row["unchanged_counts"], row["removed_counts"])
                self.assertEqual(len({c["prompt"] for c in trace if c["speaker"] == row["voter"]}), 1)
        self.assertIn("ordinary variation", report["interpretation"])

    def test_no_north_hill_intervention_and_no_calls_with_missing_links(self):
        run = _play(NORTH, {})
        report, stored, trace, calls = _measure(NORTH, run, lambda _: self.fail("Unexpected replay"))
        self.assertEqual((report["comparisons"], stored, trace, calls), ([], {}, [], []))
        bad = _play(WEATHER, {})
        vote = next(r for r in bad.records if r["kind"] == "agent_update"
                    and r["payload"]["decision"]["response"]["phase"] == "post")
        write_full_lists(bad.records)
        vote["provenance"]["derived_from"] = []
        with self.assertRaisesRegex(ValueError, "Missing input links"):
            _measure(WEATHER, bad, lambda _: self.fail("No calls without the original input links"))
