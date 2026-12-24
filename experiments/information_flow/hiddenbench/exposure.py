"""Check which scripted voters saw two verbatim warnings before casting a vote."""

from __future__ import annotations

import json

from doagent.records import shown_ids

from .cases import PLAYERS

RIVER = "The river level is just below the bridge to West City."
DAM = "The dam upstream will release water in a minute."


def _both(votes: dict[str, set[str]]) -> list[str]:
    if set(votes) != set(PLAYERS):
        raise ValueError("Expected one vote per player")
    return [p for p in PLAYERS if {RIVER, DAM} <= votes[p]]


def _snapshot(votes: dict, voter: str, evidence: set[str]) -> None:
    if voter in votes:
        raise ValueError(f"Duplicate vote for {voter}")
    votes[voter] = evidence.copy()


def from_events(events: list[dict], phase: str = "post") -> list[str]:
    """Find both warnings in the game ledger at the instant each player votes.

    Args:
        events: Evaluator-only deals, speeches and votes in game order.
        phase: Vote to inspect, either pre or post.

    Returns:
        Voters who received both exact warnings before their vote.
    """
    received = {p: set() for p in PLAYERS}
    votes = {}
    for event in events:
        if event["kind"] in ("deal", "speech"):
            for player in event["recipients"]:
                received[player].add(event["text"])
        elif event["kind"] == "vote" and event["phase"] == phase:
            player = event["voter"]
            _snapshot(votes, player, received[player])
    return _both(votes)


def from_records(records: list[dict], phase: str = "post") -> list[str]:
    """Follow each vote's stored input links to its facts and discussion messages.

    Args:
        records: The session export, without prompts from the trace or the evaluator key.
        phase: Vote to inspect, either pre or post.

    Returns:
        Voters with both exact warnings among their linked inputs.
    """
    by_id = {r["id"]: r for r in records}
    votes = {}
    for row in records:
        if row["kind"] != "agent_update" or row["payload"]["decision"]["response"]["phase"] != phase:
            continue
        sources = (by_id[i] for i in shown_ids(row, by_id.get))
        evidence = {r["payload"]["text"] for r in sources if r["kind"] in ("fact", "message")}
        _snapshot(votes, row["actor"], evidence)
    return _both(votes)


def from_calls(calls: list[dict], phase: str = "post") -> list[str]:
    """Read only the actual inputs to the scripted voting calls.

    Args:
        calls: Speaker, turn, phase, prompt and reply captured at each call.
        phase: Vote to inspect, either pre or post.

    Returns:
        Voters whose voting prompt contained both exact warnings.
    """
    votes = {}
    for call in calls:
        if call["phase"] == phase:
            prompt = json.loads(call["prompt"])
            evidence = set(prompt["facts"]) | {m["text"] for m in prompt["messages"]}
            _snapshot(votes, call["speaker"], evidence)
    return _both(votes)
