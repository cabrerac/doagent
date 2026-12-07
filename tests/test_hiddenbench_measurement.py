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
from experiments.information_flow.hiddenbench.calls import BudgetExceeded, CallMeter, ProviderCallFailed, fake_client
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

    def test_timeout_retry_preserves_vote_live_provenance_and_budget(self):
        requests = []
        progress = []

        def display(message):
            progress.append(message)
            if "games saved" in message:
                saved = json.loads((self.root / "capture.json").read_text())["games"]
                self.assertIn(f"{len(saved)}/3 games saved", message)

        def client(**kwargs):
            self.assertTrue(progress[-1].endswith("starting"))
            requests.append(kwargs)
            if len(requests) == 1:
                raise TimeoutError("private provider text")
            if len(requests) == 2:
                failed, = meter.journal.read_text().splitlines()
                self.assertEqual(json.loads(failed)["diagnostic"]["retry"], "scheduled")
            response = fake_client(**kwargs)
            return LLMResponse(response.text, "openai", "test", "resolved", response.usage)

        meter = self.meter(37, client)
        meter.progress = display
        with patch("experiments.information_flow.hiddenbench.calls.sleep") as pause:
            capture(self.root, Settings("kimi", "test", 0.7, 1, 1), meter)
        pause.assert_called_once_with(1)
        self.assertEqual(requests[0], requests[1])
        self.assertEqual([(e["number"], e["request"], e["attempt"]) for e in meter.entries[:3]],
                         [(1, 1, 1), (2, 1, 2), (3, 3, 1)])
        self.assertEqual(len(json.loads((self.root / "traces/case-1-001.json").read_text())), 12)
        manifest = json.loads((self.root / "capture.json").read_text())
        self.assertEqual(manifest["usage"]["player"]["calls"], 37)
        self.assertEqual(manifest["usage"]["player"]["failed"], 1)
        self.assertEqual(manifest["status"], "complete")
        games = json.loads((self.root / "native-local-games.json").read_text())
        self.assertEqual([g["mode"] for g in games], ["live"] * 3)
        self.assertIn("3/3 games saved", progress[-1])

    def test_retry_exhausted_disabled_or_out_of_budget_never_sends_extra_call(self):
        for retries, limit, count, reason in [(1, 9, 2, "retry limit reached"),
                                               (0, 9, 1, "retry limit reached"),
                                               (1, 1, 1, "budget exhausted")]:
            with self.subTest(retries=retries, limit=limit):
                client = Mock(side_effect=TimeoutError("do not expose"))
                meter = CallMeter(client, limit, self.root / f"{retries}-{limit}.jsonl", timeout_retries=retries)
                with patch("experiments.information_flow.hiddenbench.calls.sleep") as pause:
                    with self.assertRaisesRegex(ProviderCallFailed, reason):
                        meter.caller("replay", "test", 0.7, "case-2-001")("hidden input")
                self.assertEqual(pause.call_count, count - 1)
                self.assertEqual(client.call_count, count)
                self.assertEqual([e["status"] for e in meter.entries], ["failed"] * count)
                self.assertEqual(len(meter.journal.read_text().splitlines()), count)

    def test_sdk_read_timeout_is_retried_using_an_offline_transport(self):
        try:
            import httpx
            import openai
        except ImportError:
            self.skipTest("The optional provider SDK is not installed")
        requests = []

        def transport(request):
            requests.append(request.content)
            if len(requests) == 1:
                raise httpx.ReadTimeout("private timeout detail", request=request)
            return httpx.Response(200, json={
                "id": "test", "object": "chat.completion", "model": "m", "created": 0,
                "choices": [{"index": 0, "finish_reason": "stop",
                             "message": {"role": "assistant", "content": "reply"}}],
            })

        make_sdk = openai.OpenAI
        with httpx.Client(transport=httpx.MockTransport(transport)) as http:
            with patch.object(openai, "OpenAI", side_effect=lambda **opts: make_sdk(http_client=http, **opts)):
                with patch("examples._shared.llm_client.load_dotenv"):
                    meter = self.meter(2, create_llm_client(api_key="unused", max_retries=0))
            with patch("experiments.information_flow.hiddenbench.calls.sleep"):
                self.assertEqual(meter.caller("judge_records", "m", 0, "test")("input"), "reply")
        self.assertEqual(len(requests), 2)
        self.assertEqual(requests[0], requests[1])
        self.assertEqual(meter.entries[0]["diagnostic"]["cause_type"], "ReadTimeout")
        self.assertNotIn("private timeout detail", meter.journal.read_text())

    def _proxy_meter(self, headers):
        """Return a meter on the real SDK client, the requests it sent and the open transport."""
        try:
            import httpx
            import openai
        except ImportError:
            self.skipTest("The optional provider SDK is not installed")
        requests = []

        def transport(request):
            requests.append(json.loads(request.content))
            return httpx.Response(200, headers=headers, json={
                "id": f"reply-{len(requests)}", "object": "chat.completion", "model": "m", "created": 0,
                "choices": [{"index": 0, "finish_reason": "stop",
                             "message": {"role": "assistant", "content": "private reply"}}],
            })

        http = httpx.Client(transport=httpx.MockTransport(transport))
        self.addCleanup(http.close)
        make_sdk = openai.OpenAI
        with patch.object(openai, "OpenAI", side_effect=lambda **opts: make_sdk(http_client=http, **opts)):
            with patch("examples._shared.llm_client.load_dotenv"):
                client = create_llm_client(api_key="unused", max_retries=0, fresh_replies=True)
        return self.meter(5, client), requests

    def test_fresh_replies_ask_the_proxy_to_skip_and_not_store_its_cache(self):
        meter, requests = self._proxy_meter({})
        self.assertEqual(meter.caller("player", "m", 0.7, "case-1-001")("input"), "private reply")
        self.assertEqual(requests[0]["cache"], {"no-cache": True, "no-store": True})
        self.assertEqual(requests[0]["temperature"], 0.7)
        self.assertEqual((meter.entries[0]["status"], meter.entries[0]["cached"]), ("ok", False))

    def test_cached_reply_stops_without_retry_or_logging_its_text(self):
        meter, requests = self._proxy_meter({"x-litellm-cache-key": "abc"})
        with patch("experiments.information_flow.hiddenbench.calls.sleep") as pause:
            with self.assertRaisesRegex(ProviderCallFailed, "cached reply"):
                meter.caller("replay", "m", 0.7, "case-2-001")("input")
        pause.assert_not_called()
        self.assertEqual(len(requests), 1)
        entry, = meter.entries
        self.assertEqual((entry["status"], entry["failure"], entry["cached"]), ("failed", "cached_reply", True))
        self.assertNotIn("private reply", meter.journal.read_text())

    def test_bad_request_keeps_actionable_details_in_manifest_but_not_raw_provider_text(self):
        class BadRequestError(Exception):
            status_code = 400
            code = "model_not_found"
            param = "model"

        client = Mock(side_effect=BadRequestError("secret credential and original prompt"))
        meter = self.meter(client=client)
        messages = []
        meter.progress = messages.append
        with self.assertRaisesRegex(ProviderCallFailed, "http_status=400") as error:
            capture(self.root, self.settings, meter)
        client.assert_called_once()
        state = json.loads((self.root / "capture.json").read_text())
        details = state["failure_details"]
        self.assertEqual((state["status"], details["stage"], details["game"], details["role"]),
                         ("partial", "capture/play", "case-1-001", "player"))
        self.assertEqual(details["diagnostic"]["provider_code"], "model_not_found")
        self.assertEqual(details["diagnostic"]["parameter"], "model")
        self.assertIn("model ID", details["reason"])
        self.assertFalse(any("games saved" in line for line in messages))
        for text in (str(error.exception), json.dumps(state), meter.journal.read_text(), str(messages)):
            self.assertNotIn("secret credential", text)
            self.assertNotIn("original prompt", text)
        # Provider fields can also contain arbitrary response text.
        client.side_effect.code = client.side_effect.param = "secret credential"
        with self.assertRaises(ProviderCallFailed):
            meter.caller("player", "test", 0.7, "test")("input")
        self.assertNotIn("secret credential", meter.journal.read_text())

    def test_invalid_vote_records_local_cause_but_does_not_retry(self):
        client = Mock(return_value=LLMResponse("bad private vote", "test", "test", "test", {}))
        meter = self.meter(client=client)
        with self.assertRaises(ValueError):
            capture(self.root, self.settings, meter)
        client.assert_called_once()
        state = json.loads((self.root / "capture.json").read_text())
        self.assertEqual(state["failure_details"]["location"], "parse_vote")
        self.assertIn("valid vote", state["failure_details"]["reason"])
        self.assertNotIn("bad private vote", json.dumps(state))
        self.assertEqual(meter.entries[0]["status"], "ok")

    def test_measurement_failure_identifies_the_audit_stage_and_attempt(self):
        capture(self.root, self.settings, self.meter())

        def client(**kwargs):
            if kwargs["messages"][0]["content"].startswith("Reading: traces"):
                raise TimeoutError("private detail")
            return fake_client(**kwargs)

        meter = CallMeter(client, 20, self.root / "audit.jsonl", timeout_retries=0)
        out = self.root / "scores"
        with self.assertRaises(ProviderCallFailed):
            measure(self.root, out, meter, judge_model="judge", repeats=1)
        report = json.loads((out / "report.json").read_text())
        details = report["failure_details"]
        self.assertEqual((report["status"], details["stage"], details["role"], details["number"]),
                         ("partial", "measure/score", "judge_traces", 2))
        self.assertEqual(report["measurement_usage"]["judge_traces"]["failed"], 1)

    def test_cli_wires_provider_timeout_without_enabling_sdk_retries(self):
        with patch("experiments.runners.hiddenbench_measure.create_llm_client",
                   return_value=Mock(side_effect=TimeoutError())) as factory:
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err:
                with self.assertRaises(ProviderCallFailed):
                    main(["capture", "--output-base", str(self.root), "--mode", "kimi", "--max-calls", "10",
                          "--games", "1", "--rounds", "1", "--timeout-seconds", "90", "--timeout-retries", "0"])
        factory.assert_called_once_with(timeout=90, max_retries=0, reported_usage_only=True, fresh_replies=True)
        factory.return_value.assert_called_once()
        self.assertIn("attempt 1/10", err.getvalue())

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
            with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
                main(["run", "--output-base", str(self.root)])
            sdk.assert_not_called()
        result, = self.root.iterdir()
        self.assertEqual(out.getvalue().splitlines(), [str(result)])
        self.assertIn("capture | 3/3 games saved", err.getvalue())
        self.assertIn("measure | 3/3 games scored and saved", err.getvalue())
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
