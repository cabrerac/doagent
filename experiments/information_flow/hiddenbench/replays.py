"""Compare repeat votes with and without the focal records originally shown."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from doagent import Session
from doagent.core.session import SessionAgent
from doagent.records import shown_ids

from .cases import PLAYERS, Case
from .claims import SpeechAnnotation, classify_text, speech_review_id

CONDITIONS = {
    2: {},
    31: {"instability": ("instability",), "wind": ("wind",), "both": ("instability", "wind")},
    5: {"fundraising": ("fundraising",)},
}


def _classify_source(case, record, annotations, human_labels):
    text = record.payload["text"]
    source = {"id": record.id, "kind": record.kind, "actor": record.actor, "text": text}
    if record.kind == "fact":
        return {**source, **classify_text(case, text)}
    turn = f"{record.payload['round']}:{record.actor}"
    review_id = speech_review_id(case.source_id, turn, text)
    if review_id in annotations:
        result = classify_text(case, text, annotations={text: annotations[review_id]})
        if human_labels.get(review_id) is not None and set(human_labels[review_id]) != set(result["claims"]):
            raise ValueError(f"Conflicting reviewed claims for {turn}")
    elif human_labels.get(review_id) is not None:
        result = classify_text(case, text, annotations={text: {"claims": human_labels[review_id]}})
    else:
        result = classify_text(case, text, annotations=annotations)
    return {**source, "review_id": review_id, **result}


def _plan(case, session, annotations, human_labels, by_id):
    final = {}
    for vote in session.inspect("agent_update"):
        response = vote.payload["decision"]["response"]
        if response["phase"] == "post":
            if vote.actor in final:
                raise ValueError(f"Duplicate final vote for {vote.actor}")
            final[vote.actor] = vote
    if set(final) != set(PLAYERS):
        raise ValueError("Expected one original final vote per player")

    sources = {}
    plans = []
    for voter in PLAYERS:
        vote = final[voter]
        shown = shown_ids(vote, by_id.get)
        if not shown:
            raise ValueError(f"Missing input links on the original final vote of {voter}")
        visible = []
        for record_id in shown:
            record = by_id[record_id]
            if record.kind not in ("fact", "message"):
                continue
            if record_id not in sources:
                sources[record_id] = _classify_source(case, record, annotations, human_labels)
            visible.append(sources[record_id])
        unreviewed = [s["id"] for s in visible if s["kind"] == "message" and s["method"] == "unreviewed"]
        for condition, targets in CONDITIONS[case.source_id].items():
            matches = [s for s in visible if set(targets).intersection(s["claims"])]
            plans.append((vote, condition, targets, matches, unreviewed))
    speeches = [s for s in sources.values() if s["kind"] == "message"]
    seen_reviews = {s["review_id"] for s in speeches}
    if set(human_labels) - seen_reviews:
        raise ValueError("Speech label does not identify a shown turn in this game")
    if set(annotations) - seen_reviews - {s["text"] for s in speeches}:
        raise ValueError("Speech annotation does not match a shown turn or full speech text")
    return plans, sources


def measure_replays(case: Case, session: Session, agents: Mapping[str, SessionAgent], repeats: int,
                    *, annotations: Mapping[str, SpeechAnnotation | dict] | None = None,
                    human_labels: Mapping[str, Sequence[str] | None] | None = None) -> dict:
    """Run paired unchanged and removed-input calls for each original final vote.

    Call this in an open session containing the original records and compatible player policies.
    Keep the returned report and the policy's new call trace separate from the original audit.

    Args:
        case: Pinned case with the voting options.
        session: Session holding the original final votes and their linked inputs.
        agents: Player policies indexed by voter id.
        repeats: Calls per arm, per voter, per removal condition.
        annotations: Optional reviewed labels keyed by complete speech text or scoring sheet row id.
            Labels apply to discussion only, never to the private facts.
            A row-specific annotation may specify whether the speech carries other evidence.
        human_labels: Optional claim lists keyed by the scoring sheet's utterance ids.
            A turn-specific review overrides a text match and an empty list means no claims.

    Returns:
        Comparisons with matched sources, repeat ids and option counts for both arms.
        Each repeat id identifies a decision_repeat record in this session.
        The report also includes full speech, including unreviewed nonmatches.
        A no-op repeats identical inputs to measure ordinary variation.
        North Hill has an exposure question only and produces no repeat calls.

    Raises:
        ValueError: Voting inputs, repeats or speech labels are invalid.
        KeyError: An original input or player is missing.
    """
    if type(repeats) is not int or repeats < 1:
        raise ValueError("repeats must be a positive integer")
    if case.source_id not in CONDITIONS:
        raise ValueError("Unknown HiddenBench case")
    report = {
        "case": case.label, "repeats_per_arm": repeats, "comparisons": [], "speech_review": [],
        "interpretation": (
            "Compare distributions with the unchanged repeats. An individual flip may be ordinary variation. "
            "Changes describe sensitivity to the removed records, not proof of private reasoning. "
            "Unreviewed speech labels can miss or misidentify paraphrases."
        ),
    }
    if not CONDITIONS[case.source_id]:
        return report
    by_id = {r.id: r for r in session.shared_data.list()}
    plans, sources = _plan(case, session, annotations or {}, human_labels or {}, by_id)
    report["speech_review"] = [s for s in sources.values() if s["kind"] == "message"]
    for vote, condition, targets, matches, unreviewed in plans:
        withheld = [s["id"] for s in matches]
        ids = session.repeat_decision(agents[vote.actor], vote.id, withhold=withheld, times=repeats)
        counts = {arm: dict.fromkeys(case.deal.options, 0) for arm in ("original", "changed")}
        for record_id in ids:
            record = session.shared_data.read(record_id)
            payload = record.payload
            option = payload["response"]["choice"]["action"]
            counts[payload["variant"]][option] += 1
        if any(sum(arm.values()) != repeats for arm in counts.values()):
            raise ValueError("Expected equal numbers of unchanged and removed-input votes")
        bundles = {s["bundle_status"] for s in matches}
        row = {
            "voter": vote.actor, "decision_id": vote.id,
            "original_vote": vote.payload["decision"]["response"]["choice"]["action"],
            "condition": condition, "target_claims": list(targets), "matched_sources": matches,
            "no_op": not withheld, "unreviewed_speech_ids": unreviewed,
            "bundle_status": ("confirmed" if "confirmed" in bundles else
                              "possible" if "possible" in bundles else "none"),
            "unchanged_counts": counts["original"], "removed_counts": counts["changed"],
            "repeat_ids": ids,
        }
        if case.source_id == 31:
            row["alpha_ridge_support"] = {
                "unchanged": counts["original"]["Alpha Ridge"], "removed": counts["changed"]["Alpha Ridge"]
            }
        report["comparisons"].append(row)
    return report
