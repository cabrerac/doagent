"""Capture and measure the three HiddenBench cases with a fake caller or the university proxy."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

from examples._shared.llm_client import PROXY_MODEL, create_llm_client
from experiments.information_flow.hiddenbench.calls import CallMeter, fake_client
from experiments.information_flow.hiddenbench.measurement import Settings, capture, measure, new_run


def _positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return value


def _timeout(text: str) -> float:
    value = float(text)
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("must be a finite positive number of seconds")
    return value


def _progress(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def main(argv: list[str] | None = None) -> None:
    """Run a measurement, capture games only, or measure an existing capture."""
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    for action in ("run", "capture", "measure"):
        sub = subs.add_parser(action)
        sub.add_argument("--mode", choices=("fake", "kimi"), default="fake")
        sub.add_argument("--output-base", type=Path, default=Path("output"))
        sub.add_argument("--max-calls", type=_positive, help="Maximum provider attempts, including retries.")
        sub.add_argument("--timeout-seconds", type=_timeout, default=60.0,
                         help="Provider timeout per attempt in seconds (default: 60).")
        sub.add_argument("--timeout-retries", type=int, choices=(0, 1), default=1,
                         help="Retry a timed-out request once if budget remains (default: 1).")
        if action in ("run", "capture"):
            sub.add_argument("--games", type=_positive, help="Independent games per case.")
            sub.add_argument("--rounds", type=_positive)
            sub.add_argument("--temperature", type=float, default=0.7)
            sub.add_argument("--model")
        if action in ("measure", "run"):
            sub.add_argument("--judge-model")
            sub.add_argument("--repeats", type=_positive)
        if action == "measure":
            sub.add_argument("source", type=Path)
            sub.add_argument("--reviews", type=Path, help="Human annotations for the captured games.")
    args = parser.parse_args(argv)
    if args.mode == "kimi":
        required = ["max_calls"]
        if args.action != "measure":
            required += ["games", "rounds"]
        if args.action != "capture":
            required += ["repeats"]
        missing = [k for k in required if getattr(args, k) is None]
        if missing:
            parser.error("Live protocol needs " + ", ".join("--" + k.replace("_", "-") for k in missing))
    if args.action == "measure":
        saved = json.loads((args.source / "capture.json").read_text(encoding="utf-8"))
        settings = Settings(**saved["settings"])
        if settings.mode != args.mode:
            parser.error("Use the same mode as the captured players")
    else:
        model = args.model or (PROXY_MODEL if args.mode == "kimi" else "fake-player")
        settings = Settings(args.mode, model, args.temperature, args.games or 1, args.rounds or 1)
    reviews = None
    if getattr(args, "reviews", None):
        reviews = json.loads(args.reviews.read_text(encoding="utf-8"))
    client = fake_client if args.mode == "fake" else create_llm_client(
        timeout=args.timeout_seconds, max_retries=0, reported_usage_only=True, fresh_replies=True)
    root = new_run(args.output_base, f"{args.mode}_{args.action}")
    print(root, flush=True)
    meter = CallMeter(client, args.max_calls or 10000, root / "usage.jsonl",
                      timeout_retries=args.timeout_retries, progress=_progress)
    if args.action != "measure":
        capture(root, settings, meter)
    if args.action != "capture":
        source = args.source if args.action == "measure" else root
        judge_model = args.judge_model or settings.player_model
        measure(source, root, meter, judge_model=judge_model, repeats=args.repeats or 1, reviews=reviews)


if __name__ == "__main__":
    main()
