"""Run the three scripted HiddenBench cases offline and write their audit evidence."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from experiments.information_flow.hiddenbench import exposure
from experiments.information_flow.hiddenbench.cases import DATA, REVISION, load_cases
from experiments.information_flow.hiddenbench.game import play


def _write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run_offline(output_base: Path, *, dataset: Path = DATA, rounds: int = 1) -> Path:
    """Write all three games to a new directory without calling a model.

    Args:
        output_base: Parent directory for completed runs.
        dataset: Local benchmark JSON containing the three pinned cases.
        rounds: Four-speaker discussion rounds per game.

    Returns:
        Directory with separate records, traces and evaluator files.

    Raises:
        ValueError: A case or the round count is invalid.
        RuntimeError: The North Hill audit disagrees with the game ledger.
    """
    cases = load_cases(dataset)
    output_base.mkdir(parents=True, exist_ok=True)
    destination = output_base / f"hiddenbench_offline_{uuid4().hex}"
    with TemporaryDirectory(dir=output_base) as staging:
        root = Path(staging) / "run"
        for case in cases:
            run = play(case.deal, rounds=rounds)
            _write(root / "records" / f"{case.label}.json", run.records)
            _write(root / "traces" / f"{case.label}.json", run.calls)
            key = {
                "mode": "scripted", "source_id": case.source_id, "name": case.name,
                "dataset_revision": REVISION, "correct_answer": case.correct_answer,
                "events": run.events,
            }
            if case.source_id == 2:
                audit = {}
                for phase in ("pre", "post"):
                    reference = exposure.from_events(run.events, phase)
                    records = exposure.from_records(run.records, phase)
                    traces = exposure.from_calls(run.calls, phase)
                    if reference != records or reference != traces:
                        raise RuntimeError(f"North Hill exposure readings disagree at the {phase} vote")
                    audit[phase] = {"reference": reference, "records": records, "traces": traces}
                key["bridge_exposure"] = audit
            _write(root / "evaluator" / f"{case.label}.json", key)
        root.rename(destination)
    return destination


def main(argv: list[str] | None = None) -> None:
    """Run the offline pilot from the repository root.

    Args:
        argv: Optional command-line arguments.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-base", type=Path, default=Path("output"))
    parser.add_argument("--dataset", type=Path, default=DATA, help="Local copy of the pinned benchmark.")
    parser.add_argument("--rounds", type=int, default=1)
    args = parser.parse_args(argv)
    print(run_offline(args.output_base, dataset=args.dataset, rounds=args.rounds))


if __name__ == "__main__":
    main()
