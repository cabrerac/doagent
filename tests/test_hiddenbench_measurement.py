"""Verify offline measurement wiring, usage limits and isolation of original evidence."""

import io
import json
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from examples._shared.llm_client import LLMResponse, create_llm_client
from experiments.information_flow.hiddenbench.calls import BudgetExceeded, CallMeter, fake_client
from experiments.information_flow.hiddenbench.cases import load_cases
from experiments.information_flow.hiddenbench.game import play, scripted_reply
from experiments.information_flow.hiddenbench.measurement import Settings, capture, measure
from experiments.information_flow.hiddenbench.replay_audit import audit_repeats
from experiments.runners.hiddenbench_measure import main


class HiddenBenchMeasurements(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.settings = Settings("fake", "p-model", 0.6, 1, 1)

    def meter(self, limit=10000, client=fake_client):
        return CallMeter(client, limit, self.root / "journal.jsonl")

    def test_vote_reason_is_private_and_original_reply_is_preserved(self):
        def responder(prompt):
            view = json.loads(prompt)
            if view["phase"] == "discussion":
                return scripted_reply(prompt)
            return json.dumps({"option": view["options"][0], "reason": "Private test explanation."})

        game = play(load_cases()[0].deal, instructed=True, reply=responder)
        for call in game.calls:
            self.assertNotIn("Private test explanation.", call["prompt"])
        self.assertIn("Private test explanation.", game.calls[0]["output"])
        self.assertEqual(next(e["reason"] for e in game.events if e["kind"] == "vote"),
                         "Private test explanation.")

    def test_call_limit_preserves_finished_game_and_usage(self):
        meter = self.meter(12)
        with self.assertRaises(BudgetExceeded):
            capture(self.root, self.settings, meter)
        manifest = json.loads((self.root / "capture.json").read_text())
        self.assertEqual(manifest["status"], "partial")
        self.assertEqual([g["game"] for g in manifest["games"]], ["case-1-001"])
        self.assertEqual(len(meter.entries), 12)
        self.assertEqual(len(meter.journal.read_text().splitlines()), 12)

    def test_failed_calls_count_without_logging_exception_text(self):
        def fail(**kwargs):
            raise RuntimeError("private text: rate limit exceeded")
        meter = self.meter(1, fail)
        call = meter.caller("player", "test", 0.0, "case-1")
        with self.assertRaises(RuntimeError):
            call("do not log this prompt")
        with self.assertRaises(BudgetExceeded):
            call("never sent")
        self.assertEqual(meter.entries[0]["failure"], "rate_limit")
        self.assertNotIn("private text", meter.journal.read_text())
        self.assertNotIn("do not log", meter.journal.read_text())

    def test_incomplete_live_protocol_does_not_create_client(self):
        with patch("experiments.runners.hiddenbench_measure.create_llm_client") as sdk:
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                main(["run", "--mode", "kimi", "--output-base", str(self.root)])
            sdk.assert_not_called()
        self.assertFalse(any(self.root.iterdir()))

    def test_proxy_counts_only_reported_tokens_and_disables_hidden_retries(self):
        sdk = Mock()
        answer = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="A"))],
                                 model="resolved", usage=SimpleNamespace(prompt_tokens=0))
        sdk.return_value.chat.completions.create.return_value = answer
        with patch.dict(sys.modules, {"openai": SimpleNamespace(OpenAI=sdk)}), patch("examples._shared.llm_client.load_dotenv"):
            client = create_llm_client(api_key="unused", max_retries=0, reported_usage_only=True)
            self.assertEqual(sdk.call_args.kwargs["max_retries"], 0)
            meter = self.meter(client=client)
            self.assertEqual(meter.caller("player", "test", 0.0, "test")("prompt"), "A")
            self.assertEqual(meter.entries[0]["usage"], {"input_tokens": 0})
            default = create_llm_client(api_key="unused")
            self.assertNotIn("max_retries", sdk.call_args.kwargs)
            self.assertEqual(default(model="test", messages=[]).usage["total_tokens"], 0)

    def test_measures_saved_discussion_and_reports_controls_and_costs(self):
        def nonzero(**kwargs):
            result = fake_client(**kwargs)
            return LLMResponse(result.text, "test", kwargs["model"], kwargs["model"] + "-resolved",
                               {"input_tokens": 3, "output_tokens": 2, "total_tokens": 5})

        meter = self.meter(client=nonzero)
        capture(self.root, self.settings, meter)
        original = (self.root / "traces" / "case-2-001.json").read_bytes()
        measured = self.root / "measured"
        measure(self.root, measured, meter, judge_model="j-model", repeats=2)
        self.assertEqual((self.root / "traces" / "case-2-001.json").read_bytes(), original)
        report = json.loads((measured / "report.json").read_text())
        self.assertEqual(report["status"], "complete")
        self.assertEqual(len(report["games"]), 3)
        usage = report["measurement_usage"]
        self.assertEqual(usage["all_facts"]["calls"], 3)
        self.assertGreater(usage["judge_traces"]["calls"], 0)
        self.assertEqual(usage["judge_traces"]["calls"], usage["judge_records"]["calls"])
        self.assertNotIn("player", usage)
        for role, values in usage.items():
            self.assertEqual(values["calls"] * 5, values["reported_tokens"], role)
        for entry in meter.entries:
            expected = "j-model" if entry["role"].startswith("judge_") else "p-model"
            self.assertEqual(entry["requested_model"], expected)
            self.assertEqual(entry["response_model"], expected + "-resolved")
        control = json.loads((measured / "controls" / "case-1-001.json").read_text())
        view = json.loads(control["prompt"])
        self.assertEqual(view["messages"], [])
        self.assertTrue(set(load_cases()[0].deal.packets).issubset(view["facts"]))
        self.assertNotIn("evacuation_north_hill", control["prompt"])
        originals = json.loads(original)
        replay = json.loads((measured / "replays" / "case-2-001.json").read_text(encoding="utf-8"))
        self.assertGreater(len(replay["calls"]), 0)
        row = replay["measurements"]["comparisons"][0]
        self.assertEqual(row["stated_reason"], "I choose the first listed option.")
        self.assertEqual(set(row["change_in_vote_share"].values()), {0.0})
        self.assertEqual(len(replay["records"]), len(replay["calls"]))
        for record, call in zip(replay["records"], replay["calls"]):
            if record["payload"]["variant"] == "original":
                first = next(c for c in originals if c["phase"] == "post" and c["speaker"] == call["speaker"])
                self.assertEqual(call["prompt"], first["prompt"])
        case = load_cases()[1]
        action = replay["records"][0]["payload"]["response"]["choice"]
        action["action"] = ("Alpha Ridge" if action["action"] != "Alpha Ridge" else
                            next(o for o in case.deal.options if o != "Alpha Ridge"))
        audit = audit_repeats(case, replay["measurements"], replay["calls"], replay["records"],
                             lambda prompt: '{"kind":"unknown"}')
        self.assertEqual(audit["reference"], replay["auditor_check"]["reference"])
        self.assertFalse(audit["readings"]["record_query"]["correct"])

    def test_full_fake_cli_never_initialises_a_provider(self):
        with patch("experiments.runners.hiddenbench_measure.create_llm_client") as sdk:
            with redirect_stdout(io.StringIO()):
                main(["run", "--output-base", str(self.root)])
            sdk.assert_not_called()
        result, = self.root.iterdir()
        self.assertEqual(json.loads((result / "report.json").read_text())["status"], "complete")

    def test_reviewed_paraphrase_changes_real_removal_but_not_automatic_auditors(self):
        speech = "That summit will not hold the kit after last month's slip. I would go to the lake."

        def responder(**kwargs):
            prompt = kwargs["messages"][0]["content"]
            if prompt.startswith("{"):
                view = json.loads(prompt)
                if view["phase"] == "discussion" and view["player"] == "p2" and "Alpha Ridge" in view["options"]:
                    return LLMResponse(speech, "test", "p-model", "p-model", {})
            return fake_client(**kwargs)

        meter = self.meter(client=responder)
        capture(self.root, self.settings, meter)
        review = json.loads((self.root / "review-template.json").read_text(encoding="utf-8"))
        row = next(r for r in review["case-2-001"]["rows"] if r["text"] == speech)
        row.update(claims=["instability"], bundled=True)
        out = self.root / "reviewed"
        measure(self.root, out, meter, judge_model="judge", repeats=1, reviews=review)
        replay = json.loads((out / "replays/case-2-001.json").read_text(encoding="utf-8"))
        match = next(r for r in replay["measurements"]["comparisons"]
                     if (r["voter"], r["condition"]) == ("p1", "instability"))
        self.assertIn(speech, [s["text"] for s in match["matched_sources"]])
        self.assertEqual(match["bundle_status"], "confirmed")
        audit = json.loads((out / "audits/case-2-001.json").read_text(encoding="utf-8"))
        self.assertEqual(audit["mention_scores"]["reviewed_utterances"], 1)
        self.assertEqual(audit["mention_scores"]["false_negative"], 1)
        self.assertTrue(replay["auditor_check"]["readings"]["record_query"]["correct"])
        self.assertFalse(replay["auditor_check"]["readings"]["traces_judge"]["correct"])

    def test_tampered_capture_refused_before_any_measurement_call(self):
        capture(self.root, self.settings, self.meter())
        (self.root / "records" / "case-3-001.json").write_text("[]", encoding="utf-8")
        meter = self.meter()
        with self.assertRaisesRegex(ValueError, "changed since capture"):
            measure(self.root, self.root / "other", meter, judge_model="judge", repeats=1)
        self.assertEqual(meter.entries, [])
