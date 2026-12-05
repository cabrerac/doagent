"""Capture independent games and measure them without replaying the discussion."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from doagent.records import SimpleRecord
from examples._shared.llm_client import PROXY_BASE_URL

from .calls import BudgetExceeded, CallMeter, ProviderCallFailed, totals
from .cases import REVISION, Case, fact_texts, load_cases
from .claims import SpeechAnnotation
from .game import GameRun, VOTE_INSTRUCTION, parse_vote, play, player_session
from .replay_audit import audit_repeats, describe_replays
from .scoring import annotation_sheet


@dataclass(frozen=True)
class Settings:
    """Specify the independent game count, discussion length and player model."""

    mode: str
    player_model: str
    temperature: float
    games: int
    rounds: int

    def __post_init__(self):
        if self.mode not in ("fake", "kimi") or not self.player_model.strip():
            raise ValueError("Select fake or kimi mode and a player model")
        for value in (self.games, self.rounds):
            if type(value) is not int or value < 1:
                raise ValueError("games and rounds must be positive integers")
        if not math.isfinite(self.temperature) or not 0 <= self.temperature <= 2:
            raise ValueError("temperature must be between zero and two")


def _write(path: Path, data: object) -> dict:
    start = perf_counter()
    encoded = (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(encoded)
    temporary.replace(path)
    return {"bytes": len(encoded), "export_seconds": perf_counter() - start,
            "sha256": hashlib.sha256(encoded).hexdigest()}


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def new_run(output_base: Path, prefix: str) -> Path:
    """Create a fresh results directory without overwriting an earlier run."""
    root = output_base / f"hiddenbench_{prefix}_{uuid4().hex}"
    root.mkdir(parents=True)
    return root


def _mark_partial(state: dict, exc: BaseException, stage: str, game: str | None, meter: CallMeter) -> None:
    """Keep the failing stage and safe diagnostic details alongside the completed games."""
    details = {"stage": stage, "game": game}
    if isinstance(exc, ProviderCallFailed):
        details.update(exc.details)
        reason = str(exc)
    else:
        tb = exc.__traceback__
        while tb and tb.tb_next:
            tb = tb.tb_next
        location = tb.tb_frame.f_code.co_name if tb else "unknown"
        details["location"] = location
        if isinstance(exc, BudgetExceeded):
            reason = str(exc)
        elif isinstance(exc, KeyboardInterrupt):
            reason = "Interrupted by the operator."
        elif location == "parse_vote":
            reason = "The model reply did not contain a valid vote for a listed option."
        elif isinstance(exc, OSError) and exc.errno is not None:
            reason = f"Operating system error {exc.errno} in {location}."
        else:
            reason = f"{type(exc).__name__} in {location}."
    details["reason"] = reason
    state.update(status="partial", failure=type(exc).__name__, failure_details=details)
    meter.notify(f"{stage} stopped at {game or 'setup'}: {reason}")


def capture(root: Path, settings: Settings, meter: CallMeter) -> Path:
    """Capture each discussion once and checkpoint its evidence before starting the next game."""
    manifest = {"schema": 1, "dataset_revision": REVISION, "settings": asdict(settings),
                "status": "in_progress", "games": []}
    path = root / "capture.json"
    if path.exists():
        raise FileExistsError(path)
    _write(path, manifest)
    review_sheets = {}
    native_games = []
    stage, name = "capture/setup", None
    try:
        cases = load_cases()
        total = len(cases) * settings.games
        for case in cases:
            for index in range(1, settings.games + 1):
                name = f"{case.label}-{index:03d}"
                stage = "capture/play"
                meter.notify(f"capture | game {len(manifest['games']) + 1}/{total} {name} starting")
                caller = meter.caller("player", settings.player_model, settings.temperature, name)
                start = perf_counter()
                run = play(case.deal, rounds=settings.rounds, reply=caller, instructed=True)
                seconds = perf_counter() - start
                stage = "capture/save"
                files = {}
                for kind, data in (("records", run.records), ("traces", run.calls), ("evaluator", run.events)):
                    files[kind] = _write(root / kind / f"{name}.json", data)
                review_sheets[name] = annotation_sheet(case, run)
                for row in review_sheets[name]["rows"]:
                    row["bundled"] = None
                _write(root / "review-template.json", review_sheets)
                providers = {e["provider"] for e in meter.entries if e["game"] == name
                             and e["role"] == "player" and e["status"] == "ok"}
                live = settings.mode == "kimi" and providers == {"openai"}
                native_games.append({
                    "game_id": f"{root.name}/{name}", "source_id": case.source_id,
                    "mode": "live" if live else "fake", "dataset_revision": REVISION, "profile": "hidden",
                    "model": settings.player_model, "rounds": settings.rounds,
                    "base_url": PROXY_BASE_URL if live else None, "temperature": settings.temperature,
                    "post_votes": {e["voter"]: e["option"] for e in run.events
                                   if e["kind"] == "vote" and e["phase"] == "post"},
                })
                _write(root / "native-local-games.json", native_games)
                manifest["games"].append({"game": name, "case": case.label, "source_id": case.source_id,
                                          "index": index, "play_seconds": seconds, "files": files})
                _write(path, manifest)
                meter.notify(f"capture | {len(manifest['games'])}/{total} games saved ({name})")
        manifest["status"] = "complete"
    except (Exception, KeyboardInterrupt) as exc:
        _mark_partial(manifest, exc, stage, name, meter)
        raise
    finally:
        manifest["usage"] = totals([e for e in meter.entries if e["role"] == "player"])
        _write(path, manifest)
    return root


def _restore_game(root: Path, entry: dict) -> GameRun:
    artifacts = []
    for kind in ("records", "traces", "evaluator"):
        data = (root / kind / f"{entry['game']}.json").read_bytes()
        if hashlib.sha256(data).hexdigest() != entry["files"][kind]["sha256"]:
            raise ValueError(f"{kind} has changed since capture for {entry['game']}")
        artifacts.append(json.loads(data))
    return GameRun(*artifacts)


def _control(case: Case, caller) -> dict:
    deal = case.deal
    facts = list(dict.fromkeys(f for packet in (*deal.shared, *deal.packets) for f in fact_texts(packet)))
    prompt = json.dumps({"player": "p1", "round": 0, "phase": "pre", "description": deal.description,
                         "options": list(deal.options), "facts": facts, "messages": [],
                         "instruction": VOTE_INSTRUCTION}, ensure_ascii=False)
    output = caller(prompt)
    option, reason = parse_vote(output, list(deal.options))
    return {"prompt": prompt, "output": output, "option": option, "reason": reason,
            "correct": option == case.correct_answer}


def _review(case, run, supplied):
    if not isinstance(supplied, dict) or not isinstance(supplied.get("rows", []), list):
        raise ValueError("Expected review rows for a captured game")
    sheet = annotation_sheet(case, run)
    known = {row["id"]: row for row in sheet["rows"]}
    labels = {}
    annotations = {}
    seen = set()
    for row in supplied.get("rows", []):
        key = row.get("id") if isinstance(row, dict) else None
        if not isinstance(key, str) or key not in known or key in seen or row.get("text") != known[key]["text"]:
            raise ValueError("Review does not match the original utterance")
        seen.add(key)
        if row.get("bundled") is not None and type(row["bundled"]) is not bool:
            raise ValueError("bundled must be true, false or null")
        if row.get("claims") is None:
            continue
        claims = row["claims"]
        if not isinstance(claims, list) or not all(isinstance(c, str) and c in sheet["definitions"] for c in claims):
            raise ValueError("Invalid reviewed claim labels")
        labels[key] = claims
        if type(row.get("bundled")) is bool:
            annotations[key] = SpeechAnnotation(tuple(claims), row["bundled"])
    return labels, annotations


def _case_summaries(games: list[dict]) -> dict:
    """Pool ballots and audit scores within a case without counting replays as games."""
    summaries = {}
    for label in sorted({g["case"] for g in games}):
        selected = [g for g in games if g["case"] == label]
        n = len(selected)
        readings = {}
        for game in selected:
            for name, result in game["audit_accuracy"].items():
                row = readings.setdefault(name, {"correct": 0, "scorable": 0, "unscorable": 0})
                for field in row:
                    row[field] += result[field]
        for row in readings.values():
            row["accuracy"] = row["correct"] / row["scorable"] if row["scorable"] else None
        summaries[label] = {
            "independent_games": n, "post_votes": sum(len(g["post_votes"]) for g in selected),
            "post_individual_accuracy": sum(g["individual_accuracy"] for g in selected) / n,
            "post_majority_accuracy": sum(g["majority_correct"] for g in selected) / n,
            "all_facts_accuracy": sum(g["all_facts_correct"] for g in selected) / n,
            "original_game_audits": readings,
        }
    return summaries


def measure(source: Path, root: Path, meter: CallMeter, *, judge_model: str, repeats: int,
            reviews: dict | None = None) -> Path:
    """Measure saved games with the same player model for both replay conditions and the control.

    Args:
        source: Directory containing a capture manifest and its untouched evidence.
        root: Fresh directory for scores, controls and replay artifacts.
        meter: Caller with usage accounting and a finite call budget.
        judge_model: Model used for both evidence readings.
        repeats: Number of repeats per condition and final vote.
        reviews: Optional human annotations keyed by captured game name.

    Returns:
        Directory containing the measurement report.
    """
    from .replays import measure_replays
    from .scoring import score_game

    if type(repeats) is not int or repeats < 1 or not judge_model.strip():
        raise ValueError("Specify a judge model and a positive repeat count")
    manifest = _read(source / "capture.json")
    if manifest["dataset_revision"] != REVISION or not manifest["games"]:
        raise ValueError("Expected captured games from the pinned revision")
    settings = Settings(**manifest["settings"])
    reviews = {} if reviews is None else reviews
    if not isinstance(reviews, dict) or set(reviews) - {entry["game"] for entry in manifest["games"]}:
        raise ValueError("Review file refers to a game outside this capture")
    cases = {case.label: case for case in load_cases()}
    start_index = len(meter.entries)
    report = {"schema": 1, "capture": str(source.resolve()), "capture_status": manifest["status"],
              "settings": asdict(settings), "judge_model": judge_model, "repeats": repeats,
              "capture_usage": manifest["usage"], "status": "in_progress", "games": []}
    path = root / "report.json"
    if path.exists():
        raise FileExistsError(path)
    _write(path, report)
    stage, name = "measure/verify", None
    total = len(manifest["games"])
    try:
        # Check every input before spending model calls on the first game.
        prepared = []
        for entry in manifest["games"]:
            name, case = entry["game"], cases[entry["case"]]
            run = _restore_game(source, entry)
            labels, annotations = _review(case, run, reviews.get(name, {}))
            prepared.append((entry, name, case, run, labels, annotations))
        for entry, name, case, run, labels, annotations in prepared:
            meter.notify(f"measure | game {len(report['games']) + 1}/{total} {name} starting")
            stage = "measure/all_facts"
            control = _control(case, meter.caller("all_facts", settings.player_model, settings.temperature, name))
            _write(root / "controls" / f"{name}.json", control)
            new_calls = []
            stage = "measure/replays"
            reply = meter.caller("replay", settings.player_model, settings.temperature, name)
            with player_session(case.deal, settings.rounds, reply, new_calls, instructed=True) as (session, agents, _):
                for row in run.records:
                    session.shared_data.write(SimpleRecord(**row))
                replay = measure_replays(case, session, agents, repeats, human_labels=labels, annotations=annotations)
                repeat_records = [asdict(r) for r in session.inspect("decision_repeat")]
            describe_replays(case, replay, run.records)
            replay_path = root / "replays" / f"{name}.json"
            replay_export = {"records": repeat_records, "measurements": replay, "calls": new_calls}
            _write(replay_path, replay_export)

            def judge(prompt):
                reading = "traces" if prompt.startswith("Reading: traces") else "records"
                return meter.caller(f"judge_{reading}", judge_model, 0.0, name)(prompt)

            stage = "measure/replay_audit"
            replay_export["auditor_check"] = audit_repeats(case, replay, new_calls, repeat_records, judge)
            _write(replay_path, replay_export)
            stage = "measure/score"
            scores = score_game(case, run, judge, human_labels=labels)
            stage = "measure/save"
            _write(root / "audits" / f"{name}.json", scores)
            votes = {e["voter"]: e["option"] for e in run.events if e["kind"] == "vote" and e["phase"] == "post"}
            n_correct = sum(o == case.correct_answer for o in votes.values())
            report["games"].append({"game": name, "case": case.label, "source_id": case.source_id,
                                    "post_votes": votes, "individual_accuracy": n_correct / len(votes),
                                    "majority_correct": n_correct > len(votes) / 2,
                                    "all_facts_correct": control["correct"], "capture_cost": entry["files"],
                                    "audit_accuracy": scores["accuracy"], "mention_scores": scores["mention_scores"],
                                    "audits": f"audits/{name}.json", "replays": f"replays/{name}.json"})
            _write(path, report)
            meter.notify(f"measure | {len(report['games'])}/{total} games scored and saved ({name})")
        report["status"] = "complete" if manifest["status"] == "complete" else "partial_capture"
    except (Exception, KeyboardInterrupt) as exc:
        _mark_partial(report, exc, stage, name, meter)
        raise
    finally:
        report["measurement_usage"] = totals(meter.entries[start_index:])
        report["by_case"] = _case_summaries(report["games"])
        _write(path, report)
    return root
