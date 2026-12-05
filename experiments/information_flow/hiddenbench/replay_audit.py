"""Compare auditors on the votes observed under the actual withholding interventions."""

from __future__ import annotations

import json
from time import perf_counter

from experiments.information_flow.judge import judge_prompt, parse_judge_answer

from .cases import Case
from .claims import match_claims
from .game import parse_vote


def describe_replays(case: Case, replay: dict, original_records: list[dict]) -> None:
    """Report stated reasons beside descriptive changes in the repeat vote distribution."""
    by_id = {r["id"]: r for r in original_records}
    for row in replay["comparisons"]:
        response = by_id[row["decision_id"]]["payload"]["decision"]["response"]
        reason = response.get("explanation")
        n = replay["repeats_per_arm"]
        row["stated_reason"] = reason
        row["stated_focal_claims_automatic"] = list(match_claims(case, reason)) if reason else None
        row["change_in_vote_share"] = {option: (row["removed_counts"][option] - count) / n
                                       for option, count in row["unchanged_counts"].items()}
        row["change_in_correct_share"] = row["change_in_vote_share"][case.correct_answer]


def audit_repeats(case: Case, replay: dict, calls: list[dict], repeat_records: list[dict], judge) -> dict | None:
    """Compare vote counts from repeat calls, repeat records and two independent judge readings.

    The condition and arm are experimental assignments supplied to both readers.
    Neither reader receives aggregates, mention labels, the answer key or a prior judge response.
    The reference counts raw replies in the planned order, not the answers from the record query.
    """
    comparisons = replay["comparisons"]
    if not comparisons:
        return None
    records = {r["id"]: r for r in repeat_records}
    options = ["Alpha Ridge"] if case.source_id == 31 else list(case.deal.options)
    evidence = {"traces": [], "records": []}
    reference, query = {}, {}
    cursor = 0
    n = replay["repeats_per_arm"]
    query_seconds = 0.0
    for row in comparisons:
        condition = row["condition"]
        if condition not in reference:
            for counts in (reference, query):
                counts[condition] = {a: dict.fromkeys(options, 0) for a in ("original", "changed")}
        if len(row["repeat_ids"]) != 2 * n:
            raise ValueError("Incomplete paired replay")
        for i, record_id in enumerate(row["repeat_ids"]):
            arm = ("original", "changed")[i % 2]
            call = calls[cursor]
            cursor += 1
            if call["speaker"] != row["voter"] or call["phase"] != "post":
                raise ValueError("Replay call does not belong to this final voter")
            option, _ = parse_vote(call["output"], list(case.deal.options))
            if option in options:
                reference[condition][arm][option] += 1
            assignment = {"condition": condition, "arm": arm, "voter": row["voter"]}
            evidence["traces"].append({**assignment, "prompt": call["prompt"], "output": call["output"]})
            start = perf_counter()
            payload = records[record_id]["payload"]
            if (payload["variant"], payload["original_id"]) != (arm, row["decision_id"]):
                raise ValueError("Replay record does not match the experimental assignment")
            recorded = payload["response"]["choice"]["action"]
            if recorded in options:
                query[condition][arm][recorded] += 1
            query_seconds += perf_counter() - start
            evidence["records"].append({**assignment, "record": records[record_id]})
    if cursor != len(calls):
        raise ValueError("Unassigned replay calls")
    question = ("Across all four voters, count the observed repeat votes for "
                + ", ".join(options) + " by condition and arm. Return JSON with kind exact and value "
                "mapping condition to arm (original or changed) to option to integer count, including zeros. "
                "Return kind unknown if there is not enough evidence.")
    readings = {"record_query": {"value": query, "correct": query == reference, "seconds": query_seconds}}
    for reading in ("traces", "records"):
        start = perf_counter()
        answer = judge(judge_prompt(question, json.dumps(evidence[reading], ensure_ascii=False), reading))
        try:
            parsed = parse_judge_answer(answer)
            kind, value = parsed.kind, parsed.value
        except (ValueError, TypeError):
            kind, value = "invalid", None
        correct = kind == "exact" and json.dumps(value, sort_keys=True) == json.dumps(reference, sort_keys=True)
        readings[reading + "_judge"] = {"kind": kind, "value": value, "correct": correct,
                                         "seconds": perf_counter() - start}
    return {"question": question, "reference": reference, "readings": readings,
            "scope": "Observed repeats under the selected removals, not a causal diagnosis."}
