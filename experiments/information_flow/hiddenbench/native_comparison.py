"""Compare saved HiddenBench and DOAgent games without calling a model."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import Counter
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from .cases import DATA, PLAYERS, REVISION, Case, load_cases


HARNESS_REPO = "https://github.com/Yassellee/HiddenBench_ICML"
HARNESS_REVISION = "3be6ca16973e4fb751ffc0dfb7eb11f2d28335d1"
_PEOPLE = tuple(f"Person {n}" for n in range(1, 5))


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def _read(path: Path):
    def unique(pairs):
        obj = dict(pairs)
        _require(len(obj) == len(pairs), f"Duplicate JSON key in {path.name}")
        return obj

    raw = path.read_bytes()
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique), hashlib.sha256(raw).hexdigest()


def _matches(row: dict, expected: dict, where: str) -> None:
    _require(isinstance(row, dict), f"Expected an object at {where}")
    for key, value in expected.items():
        other = row.get(key)
        _require(key in row and type(other) is type(value) and other == value,
                 f"{where}: mismatched or missing {key}")


def _text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _timestamp(value) -> str:
    _require(_text(value), "Missing native timestamp")
    parsed = datetime.fromisoformat(value)
    _require(parsed.utcoffset() is not None, "Missing native timestamp offset")
    return value


def _condition(receipt: dict) -> dict:
    _matches(receipt, {
        "repository": HARNESS_REPO, "revision": HARNESS_REVISION, "dataset_revision": REVISION,
        "profile": "hidden", "extra_prompt": "",
    }, "native receipt")
    _require(receipt.get("provider") in ("openai", "openai-compatible", "openrouter", "google", "qwen", "together"),
             "Unknown native provider")
    _require(receipt.get("special_agent_ratio") == 1 and type(receipt["special_agent_ratio"]) in (int, float),
             "Expected the standard special_agent_ratio")
    _require(_text(receipt.get("model")), "Expected an exact model ID")
    _require(_text(receipt.get("base_url")), "Missing provider base_url")
    url = urlsplit(receipt["base_url"])
    _require(url.scheme in ("https", "http") and bool(url.hostname) and url.username is None
             and not url.query and not url.fragment, "Expected a provider URL without credentials or a query")
    _require("temperature" in receipt, "Missing sampling temperature")
    temperature = receipt["temperature"]
    _require(temperature is None or (type(temperature) in (float, int) and math.isfinite(temperature)),
             "Invalid sampling temperature")
    for key in ("rounds", "duplications"):
        _require(type(receipt.get(key)) is int and receipt[key] > 0, f"Expected a positive {key}")
    _require(type(receipt.get("seed")) is int, "Expected an explicit upstream seed")
    return {k: receipt[k] for k in ("model", "profile", "rounds")}


def _benchmark(path: Path, receipt: dict) -> list[Case]:
    rows, digest = _read(path)
    _matches(receipt, {"benchmark_sha256": digest}, "native receipt")
    cases = {case.source_id: case for case in load_cases()}
    pinned, _ = _read(DATA)
    _require(isinstance(rows, list) and bool(rows), "Expected a nonempty benchmark array")
    selected = []
    seen = set()
    for row in rows:
        _require(isinstance(row, dict) and type(row.get("id")) is int, "Missing benchmark case ID")
        key = row["id"]
        _require(key in cases and key not in seen and row in pinned,
                 f"Benchmark case {key} is duplicated or not a pinned pilot case")
        selected.append(cases[key])
        seen.add(key)
    return selected


def _people(rows, field: str) -> list:
    _require(isinstance(rows, list) and all(isinstance(row, dict) for row in rows)
             and tuple(row.get("agent") for row in rows) == _PEOPLE, f"Expected four ordered agents at {field}")
    return rows


def _native_votes(rows, case: Case) -> dict:
    votes = {}
    for row in _people(rows, "votes"):
        _require(row.get("vote") in case.deal.options and _text(row.get("rationale")),
                 "Invalid native vote or missing rationale")
        votes[row["agent"]] = row["vote"]
    return votes


def _native_game(run: dict, case: Case, condition: dict, index: int, seed: int) -> dict:
    _matches(run, {
        "task_id": case.source_id, "scenario": case.name, "correct_answer": case.correct_answer,
        "possible_answers": list(case.deal.options), "num_agents": 4, "num_special": 4,
        "seed": seed, "model": condition["model"], "profile": condition["profile"],
    }, f"native runs[{index}]")
    assigned = []
    for row in _people(run.get("fact_assignments"), "fact_assignments"):
        _matches(row, {"is_special": True}, "fact assignment")
        packet = row.get("assigned_hidden_information")
        _require(isinstance(packet, list) and len(packet) == 1 and packet[0] in case.deal.packets,
                 "Invalid assigned private packet")
        facts = row.get("visible_facts")
        _require(isinstance(facts, list) and all(isinstance(f, str) for f in facts)
                 and Counter(facts) == Counter([*case.deal.shared, *packet]), "Wrong visible facts")
        assigned.extend(packet)
    _require(Counter(assigned) == Counter(case.deal.packets), "Wrong private packet distribution")
    _native_votes(run.get("initial_votes"), case)
    rounds = run.get("rounds")
    _require(isinstance(rounds, list) and len(rounds) == condition["rounds"], "Wrong discussion length")
    transcript = []
    for number, discussion in enumerate(rounds, 1):
        _matches(discussion, {"round": number}, "discussion round")
        for msg in _people(discussion.get("messages"), "discussion messages"):
            _require(_text(msg.get("prompt")) and isinstance(msg.get("response"), str), "Missing discussion text")
            transcript.append({"round": number, "agent": msg["agent"], "response": msg["response"]})
        if number < len(rounds):
            _matches(discussion, {"votes": []}, "non-final round")
    _require(run.get("discussion_transcript") == transcript, "Discussion transcript does not match the rounds")
    votes = _native_votes(run.get("final_votes"), case)
    _matches(rounds[-1], {"votes": run["final_votes"]}, "final round")
    _matches(run, {"majority_vote": Counter(votes.values()).most_common(1)[0][0]}, "native plurality")
    return {"runs_index": index, "seed": seed, "timestamp": _timestamp(run.get("timestamp")), "post_votes": votes}


def _summary(games: list[dict], case: Case) -> dict:
    counts = [list(g["post_votes"].values()).count(case.correct_answer) for g in games]
    votes = len(PLAYERS) * len(games)
    majorities = sum(2 * correct > len(PLAYERS) for correct in counts)
    return {
        "games": games, "game_count": len(games), "vote_count": votes, "correct_votes": sum(counts),
        "correct_majorities": majorities, "post_individual_accuracy": sum(counts) / votes,
        "post_majority_accuracy": majorities / len(games),
    }


def compare_native(native_output: Path | str, local_games: list[dict], *,
                   receipt: Path | str | None = None, benchmark: Path | str = DATA) -> dict:
    """Compare final ballots in matched cases and report games separately from votes.

    Args:
        native_output: Unmodified result JSON from the pinned HiddenBench eval command.
        local_games: One live game per row, as written to native-local-games.json by capture.
        receipt: Operator's run receipt, defaulting to the sibling .receipt.json file.
        benchmark: Exact input JSON passed to the native runner.

    Returns:
        Per-case votes, game counts, accuracies, local-minus-native differences and provenance.

    Raises:
        ValueError: Evidence is missing, inconsistent, duplicated or from a different condition.
        OSError: An artifact cannot be read.
    """
    path = Path(native_output)
    receipt_path = Path(receipt) if receipt is not None else path.with_suffix(".receipt.json")
    provenance, receipt_digest = _read(receipt_path)
    raw, result_digest = _read(path)
    _matches(provenance, {"output_sha256": result_digest}, "native receipt")
    condition = _condition(provenance)
    cases = _benchmark(Path(benchmark), provenance)
    _require(isinstance(raw, dict), "Expected native eval output")
    _matches(raw.get("metadata"), {
        "benchmark": "HiddenBench", **condition, "duplications": provenance["duplications"],
        "seed": provenance["seed"],
    }, "native metadata")
    created_at = _timestamp(raw["metadata"].get("created_at"))
    runs = raw.get("runs")
    duplications = provenance["duplications"]
    _require(isinstance(runs, list) and len(runs) == len(cases) * duplications, "Missing or extra native runs")
    native = {case.source_id: [] for case in cases}
    for index, run in enumerate(runs):
        task_index, repeat = divmod(index, duplications)
        case = cases[task_index]
        seed = provenance["seed"] + task_index * 10_000 + repeat
        native[case.source_id].append(_native_game(run, case, condition, index, seed))

    by_id = {c.source_id: c for c in cases}
    local = {key: [] for key in by_id}
    seen = set()
    _require(isinstance(local_games, list) and bool(local_games), "Expected local game-level post votes")
    for game in local_games:
        _matches(game, {**condition, "mode": "live", "dataset_revision": REVISION,
                        "base_url": provenance["base_url"]}, "local game")
        temp = game.get("temperature")
        _require("temperature" in game and type(temp) in (type(None), int, float)
                 and temp == provenance["temperature"], "Mismatched local temperature")
        key = game.get("source_id")
        game_id = game.get("game_id")
        _require(type(key) is int and key in by_id, "Mismatched local case ID")
        _require(_text(game_id) and (key, game_id) not in seen, "Missing or duplicate local game ID")
        seen.add((key, game_id))
        votes = game.get("post_votes")
        _require(isinstance(votes, dict) and set(votes) == set(PLAYERS)
                 and all(v in by_id[key].deal.options for v in votes.values()), "Invalid local post votes")
        local[key].append({"game_id": game_id, "post_votes": dict(votes)})

    comparisons = []
    for case in cases:
        key = case.source_id
        _require(bool(local[key]), f"No local games for native case {key}")
        native_summary = _summary(native[key], case)
        local_summary = _summary(local[key], case)
        differences = {metric: local_summary[metric] - native_summary[metric]
                       for metric in ("post_individual_accuracy", "post_majority_accuracy")}
        comparisons.append({"source_id": key, "native": native_summary, "local": local_summary,
                            "local_minus_native": differences})
    return {
        **condition, "cases": comparisons,
        "provenance": {
            "basis": "Operator-supplied run receipt and matching raw artifact, not proof of execution.",
            "created_at": created_at,
            "receipt_sha256": receipt_digest,
            **{k: provenance[k] for k in (
                "repository", "revision", "dataset_revision", "benchmark_sha256", "output_sha256",
                "base_url", "provider", "temperature", "seed", "duplications", "extra_prompt", "special_agent_ratio",
            )},
        },
    }


def main(argv: list[str] | None = None) -> None:
    """Read both game artifacts and print their comparison as JSON."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native_output", type=Path)
    parser.add_argument("local_games", type=Path)
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--benchmark", type=Path, default=DATA)
    args = parser.parse_args(argv)
    try:
        games, _ = _read(args.local_games)
        report = compare_native(args.native_output, games, receipt=args.receipt, benchmark=args.benchmark)
    except (OSError, ValueError) as exc:
        parser.exit(2, f"{parser.prog}: {exc}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
