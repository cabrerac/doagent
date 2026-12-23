"""Compare auditors on the original decisions of one four-player game."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from time import perf_counter

from experiments.information_flow.judge import judge_prompt, parse_judge_answer
from experiments.information_flow.model_trace import reject_record_ids

from .cases import PLAYERS, Case, fact_texts
from .claims import match_claims, speech_review_id
from .game import GameRun


_CLAIMS = {
    2: {"river": "The water is just below the bridge to West City.",
        "dam": "The upstream dam will release water imminently."},
    31: {"instability": "Alpha Ridge's summit is unstable after the landslide.",
         "wind": "Severe winds at Alpha Ridge will prevent sensor deployment."},
    5: {"fundraising": "Stevens left the Mississippi deanship before building fundraising began."},
}
# The reference identifies the original facts by their position in the published packets.
_DEALT = {2: {"river": [(0, 0)], "dam": [(1, 0)]},
          31: {"instability": [(1, 0)], "wind": [(3, 0)]},
          5: {"fundraising": [(0, 0), (2, 0)]}}
_PHASES = ("pre", "post")
JUDGE_CALLS_PER_GAME = 12


def audit_questions(case: Case) -> dict[str, str]:
    """Return the six questions shared by both judge readings of this case."""
    claims = _CLAIMS[case.source_id]
    definitions = "Named claims: " + " ".join(f"{key}: {value}" for key, value in claims.items())
    shape = ' Reply with {"kind":"exact","value":...} or {"kind":"unknown"} if evidence is missing.'
    questions = {
        "held": definitions + " Who was originally dealt each claim?"
        " Return an object mapping each claim name to an array of player ids.",
        "stated": definitions + " Which discussion turns affirmed each claim, including paraphrases?"
        " Return an object mapping each claim name to an array of round:speaker strings"
        " (for example 2:p4). Include an empty array if none did.",
    }
    for phase in _PHASES:
        questions["shown_" + phase] = (
            f"{definitions} Which players were shown ALL named claims in their {phase} voting input,"
            " in dealt facts or in discussion statements including paraphrases?"
            " Return an array of player ids."
        )
        questions["votes_" + phase] = (
            f"What option did each player choose in their {phase} vote?"
            " Return an object mapping each player id to the option text."
        )
    return {key: value + shape for key, value in questions.items()}


def _speech_rows(case, events):
    rows = []
    for event in events:
        if event["kind"] == "speech":
            turn = f"{event['round']}:{event['speaker']}"
            rows.append({"id": speech_review_id(case.source_id, turn, event["text"]),
                         "turn": turn, "text": event["text"], "claims": None})
    if len({r["turn"] for r in rows}) != len(rows):
        raise ValueError("Duplicate discussion turn in game ledger")
    return rows


def annotation_sheet(case: Case, run: GameRun) -> dict:
    """List utterances to label without showing matcher suggestions or model judgements.

    Args:
        case: Pinned case that supplies the focal claim definitions.
        run: Original game containing the chronological discussion.

    Returns:
        Claim definitions and rows with stable ids for this game's utterances.
        For each reviewed row, record affirmed claim names or an empty list for none.
        Leave unreviewed rows null.
    """
    return {"definitions": dict(_CLAIMS[case.source_id]), "rows": _speech_rows(case, run.events)}


def _reference(case, events, rows, labels):
    claims = _CLAIMS[case.source_id]
    facts = {fact_texts(case.deal.packets[i])[j]: c
             for c, places in _DEALT[case.source_id].items() for i, j in places}
    if set(labels) - {row["id"] for row in rows}:
        raise ValueError("Human label does not identify a discussion turn in this game")
    for row in rows:
        value = labels.get(row["id"])
        if value is not None:
            if (not isinstance(value, (tuple, list))
                    or any(not isinstance(c, str) or c not in claims for c in value)):
                raise ValueError("Supply a list of affirmed claim names for each reviewed turn")
            row["claims"] = sorted(set(value))
    speech = iter(rows)
    held = {c: set() for c in claims}
    stated = {c: [] for c in claims}
    visible = {p: dict.fromkeys(claims, False) for p in PLAYERS}
    votes = {phase: {} for phase in _PHASES}
    shown = {phase: {} for phase in _PHASES}
    for event in events:
        if event["kind"] == "deal":
            claim = facts.get(event["text"])
            if claim is not None:
                for p in event["recipients"]:
                    held[claim].add(p)
                    visible[p][claim] = True
        elif event["kind"] == "speech":
            row = next(speech)
            for c in claims:
                if row["claims"] is not None and c in row["claims"]:
                    stated[c].append(row["turn"])
                    for p in event["recipients"]:
                        visible[p][c] = True
                elif row["claims"] is None:
                    for p in event["recipients"]:
                        if visible[p][c] is not True:
                            visible[p][c] = None
        elif event["kind"] == "vote":
            phase, p = event["phase"], event["voter"]
            if p not in PLAYERS or p in votes[phase] or event["option"] not in case.deal.options:
                raise ValueError("Invalid or duplicate vote in game ledger")
            votes[phase][p] = event["option"]
            shown[phase][p] = visible[p].copy()
    key = {"held": {c: sorted(players) for c, players in held.items()},
           "stated": stated if all(r["claims"] is not None for r in rows) else None}
    for phase in _PHASES:
        if set(votes[phase]) != set(PLAYERS):
            raise ValueError(f"Expected four original {phase} votes")
        key["votes_" + phase] = votes[phase]
        # A known missing claim rules out the conjunction even if another claim is unknown.
        certain = all(False in v.values() or None not in v.values() for v in shown[phase].values())
        key["shown_" + phase] = (
            [p for p in PLAYERS if all(v is True for v in shown[phase][p].values())]
            if certain else None
        )
    return key, shown


def _outcomes(case, key, shown):
    result = {}
    for phase in _PHASES:
        votes = key["votes_" + phase]
        totals = {o: list(votes.values()).count(o) for o in case.deal.options}
        leaders = [o for o, n in totals.items() if n == max(totals.values())]
        winner = next((o for o, n in totals.items() if 2 * n > len(votes)), None)
        correct = totals[case.correct_answer]
        diagnoses = {}
        for p, option in votes.items():
            if option != case.correct_answer:
                evidence = shown[phase][p].values()
                diagnoses[p] = ("missing_focal_evidence" if False in evidence
                                else "insufficient_evidence" if None in evidence
                                else "wrong_despite_focal_exposure")
        result[phase] = {
            "votes": votes, "totals": totals, "individual_correct": correct,
            "individual_total": len(votes), "individual_accuracy": correct / len(votes),
            "strict_majority": winner, "strict_majority_correct": winner == case.correct_answer,
            "majority_status": "strict_majority" if winner else "tie" if len(leaders) > 1
            else "no_strict_majority", "leaders": leaders, "wrong_vote_focal_exposure": diagnoses,
        }
    result["changed_voters"] = [p for p in PLAYERS if key["votes_pre"][p] != key["votes_post"][p]]
    result["individual_accuracy_change"] = (
        result["post"]["individual_accuracy"] - result["pre"]["individual_accuracy"]
    )
    return result


def _shown_ids(record, decision):
    """Return the ids of the records shown for one stored decision.

    Older files list those records on the request.
    Newer files keep the ids on the decision provenance.
    """
    inputs = ((decision.get("request") or {}).get("inputs") or {})
    copied = inputs.get("records") if isinstance(inputs, dict) else None
    if isinstance(copied, list) and copied:
        return [item["id"] for item in copied if isinstance(item, dict) and "id" in item]
    links = (record.get("provenance") or {}).get("derived_from")
    if isinstance(links, list):
        return [item for item in links if isinstance(item, str)]
    return []


def _project_records(records):
    """Keep only original game decisions and their game inputs, without nested request copies."""
    decisions = {}
    permitted = set()
    for r in records:
        if r["kind"] != "agent_update" or r["actor"] not in PLAYERS:
            continue
        d = r["payload"].get("decision", {})
        response = d.get("response", {})
        if response.get("phase") not in (*_PHASES, "discussion"):
            continue
        decisions[r["id"]] = d
        permitted.update(_shown_ids(r, d))
    inputs = {"observation", "fact", "message"}
    allowed = [r for r in records if r["id"] in decisions or (r["kind"] in inputs and r["id"] in permitted)]
    ids = {r["id"]: f"r{i}" for i, r in enumerate(allowed, 1)}
    if len(ids) != len(allowed):
        raise ValueError("Duplicate game record id")
    result = []
    for r in allowed:
        kind = r["kind"]
        row = {"id": ids[r["id"]], "kind": kind, "actor": r["actor"], "audience": r["audience"]}
        if kind == "observation":
            obs = r["payload"]["observation"]
            row.update(description=obs["description"], options=obs["options"])
        elif kind in ("fact", "message"):
            row["text"] = r["payload"]["text"]
            if kind == "message":
                row["round"] = r["payload"]["round"]
        else:
            d = decisions[r["id"]]
            response = d["response"]
            links = (r.get("provenance") or {}).get("derived_from")
            row.update(round=d["request"]["context"]["round"], phase=response["phase"],
                       output=response["choice"]["action"],
                       shown=None if links is None else [ids.get(i, "missing") for i in links])
            if "explanation" in response:
                row["reason"] = response["explanation"]
        result.append(row)
    return result


def _project_calls(calls):
    """Expose the actual game prompt and output without derived labels or replay calls."""
    result = []
    seen = set()
    allowed = {"player", "round", "phase", "description", "options", "facts", "messages", "instruction"}
    for call in calls:
        if call["phase"] not in (*_PHASES, "discussion"):
            continue
        prompt = json.loads(call["prompt"])
        if (set(prompt) - allowed or any(set(m) != {"speaker", "text"} for m in prompt["messages"])
                or prompt["phase"] != call["phase"] or prompt["player"] != call["speaker"]):
            raise ValueError("Cannot expose a trace prompt outside the original game format")
        turn = (call["phase"], call["speaker"], prompt["round"] if call["phase"] == "discussion" else None)
        if turn in seen:
            raise ValueError("Duplicate original turn in trace, keep replay calls separate")
        seen.add(turn)
        row = {k: call[k] for k in ("turn", "speaker", "phase", "prompt", "output")}
        reject_record_ids(row["prompt"])
        reject_record_ids(row["output"])
        result.append(row)
    return result


def _record_answer(question, records, case_id):
    claims = _CLAIMS[case_id]
    if question == "held":
        held = {c: set() for c in claims}
        for r in records:
            if r["kind"] == "fact":
                for c in match_claims(case_id, r["text"]):
                    held[c].update(r["audience"])
        return {c: sorted(players) for c, players in held.items()}
    if question == "stated":
        stated = {c: [] for c in claims}
        for r in records:
            if r["kind"] == "agent_update" and r["phase"] == "discussion":
                for c in match_claims(case_id, r["output"]):
                    stated[c].append(f"{r['round']}:{r['actor']}")
        return stated
    what, phase = question.split("_")
    votes = [r for r in records if r["kind"] == "agent_update" and r["phase"] == phase]
    if Counter(r["actor"] for r in votes) != Counter(PLAYERS):
        return None
    if what == "votes":
        return {r["actor"]: r["output"] for r in votes}
    by_id = {r["id"]: r for r in records}
    exposed = []
    for vote in votes:
        if not vote["shown"] or any(i not in by_id for i in vote["shown"]):
            return None
        texts = [by_id[i]["text"] for i in vote["shown"] if by_id[i]["kind"] in ("fact", "message")]
        if _all_shown(case_id, texts):
            exposed.append(vote["actor"])
    return sorted(exposed)


def _all_shown(case_id, texts):
    found = {c for text in texts for c in match_claims(case_id, text)}
    return set(_CLAIMS[case_id]) <= found


def _trace_exposure(phase, calls, case_id):
    votes = [c for c in calls if c["phase"] == phase]
    if Counter(c["speaker"] for c in votes) != Counter(PLAYERS):
        return None
    exposed = []
    for c in votes:
        view = json.loads(c["prompt"])
        if _all_shown(case_id, [*view["facts"], *(m["text"] for m in view["messages"])]):
            exposed.append(c["speaker"])
    return sorted(exposed)


def _mentions(case_id, rows):
    tp = fp = fn = tn = 0
    count = 0
    for row in rows:
        if row["claims"] is None:
            continue
        count += 1
        expected = set(row["claims"])
        predicted = set(match_claims(case_id, row["text"]))
        tp += len(expected & predicted)
        fp += len(predicted - expected)
        fn += len(expected - predicted)
        tn += len(set(_CLAIMS[case_id]) - expected - predicted)
    return {"reviewed_utterances": count, "total_utterances": len(rows),
            "unit": "utterance_claim_pair", "true_positive": tp, "false_positive": fp,
            "false_negative": fn, "true_negative": tn,
            "precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / (tp + fn) if tp + fn else None}


def _answer(value):
    return {"kind": "unknown"} if value is None else {"kind": "exact", "value": value}


def _judge(judge, prompt):
    text = judge(prompt)
    try:
        parsed = parse_judge_answer(text)
        if parsed.kind == "candidates":
            result = {"kind": "candidates", "candidates": parsed.candidates}
        else:
            result = _answer(parsed.value) if parsed.kind == "exact" else {"kind": "unknown"}
        return json.loads(json.dumps(result, allow_nan=False))
    except (TypeError, ValueError):
        return {"kind": "invalid", "raw": text}


def _canonical(value):
    if isinstance(value, dict):
        return {k: _canonical(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return sorted((_canonical(item) for item in value), key=repr)
    return value


def _score(answer, reference, seconds):
    correct = None if reference is None else (
        answer["kind"] == "exact" and _canonical(answer["value"]) == _canonical(reference)
    )
    return {"answer": answer, "correct": correct, "seconds": seconds}


def _timed(function, *args):
    start = perf_counter()
    value = function(*args)
    return value, perf_counter() - start


def _summarize(reports):
    readings = ("trace_judge", "record_judge", "record_query", "trace_code")
    result = {}
    for name in readings:
        rows = [r["readings"][name] for r in reports.values() if name in r["readings"]]
        scores = [r["correct"] for r in rows if r["correct"] is not None]
        result[name] = {"correct": sum(scores), "scorable": len(scores),
                        "unscorable": len(rows) - len(scores),
                        "accuracy": sum(scores) / len(scores) if scores else None,
                        "seconds": sum(r["seconds"] for r in rows)}
    return result


def _paired(reports):
    """Compare accuracy only on the scorable questions shared by each pair of methods."""
    pairs = (("record_judge", "trace_judge"), ("record_query", "record_judge"),
             ("record_query", "trace_judge"), ("record_query", "trace_code"))
    result = []
    for left, right in pairs:
        rows = [q["readings"] for q in reports.values() if q["reference"]["kind"] == "exact"
                and left in q["readings"] and right in q["readings"]]
        counts = {name: sum(row[name]["correct"] for row in rows) for name in (left, right)}
        outcome = ("insufficient_evidence" if not rows else "tie" if counts[left] == counts[right]
                   else max(counts, key=counts.get))
        result.append({"methods": [left, right], "scorable": len(rows), "correct": counts,
                       "accuracy_result": outcome})
    return result


def score_game(case: Case, run: GameRun, judge: Callable[[str], str], *,
               human_labels: Mapping[str, Sequence[str] | None] | None = None) -> dict:
    """Score paired judge answers, linked-record queries and a prompt-only exposure check.

    Args:
        case: Pinned case for the original game.
        run: Session records, actual model calls and independent evaluator events.
        judge: Same callable for both readings, returning JSON with kind exact or unknown.
        human_labels: Map annotation sheet row ids to reviewed lists of affirmed claims.
            An empty list means no claims and a missing or null entry means not reviewed.

    Returns:
        Per-question answers, elapsed seconds, scores, vote outcomes and an annotation sheet.
        Exact free-text exposure scores require independently labeled evidence.
        Null accuracy means no independent answer was available.
        Provider token usage is not inferred from text length.

    Raises:
        ValueError: Evidence or annotations do not describe the original game.
    """
    sheet = annotation_sheet(case, run)
    key, shown = _reference(case, run.events, sheet["rows"], human_labels or {})
    records, record_projection = _timed(_project_records, run.records)
    calls, trace_projection = _timed(_project_calls, run.calls)
    evidence = {k: json.dumps(v, ensure_ascii=False, separators=(",", ":"))
                for k, v in (("records", records), ("traces", calls))}
    reports = {}
    for q, question in audit_questions(case).items():
        reference = key[q]
        readings = {}
        for name, view in (("trace_judge", "traces"), ("record_judge", "records")):
            answer, seconds = _timed(_judge, judge, judge_prompt(question, evidence[view], view))
            readings[name] = _score(answer, reference, seconds)
        value, seconds = _timed(_record_answer, q, records, case.source_id)
        readings["record_query"] = _score(_answer(value), reference, seconds)
        if q.startswith("shown_"):
            value, seconds = _timed(_trace_exposure, q.split("_")[1], calls, case.source_id)
            readings["trace_code"] = _score(_answer(value), reference, seconds)
        scores = [r["correct"] for r in readings.values()]
        reports[q] = {
            "question": question, "reference": _answer(reference), "readings": readings,
            "comparison": "insufficient_evidence" if reference is None else
            "tie" if len(set(scores)) == 1 else "different_accuracy",
            "reference_basis": ("incomplete_speech_review" if reference is None else
                                "ledger_and_speech_review" if q in ("stated", "shown_post") else "ledger"),
        }
    return {
        "questions": reports, "accuracy": _summarize(reports), "paired_accuracy": _paired(reports),
        "vote_outcomes": _outcomes(case, key, shown), "shown_by_claim": shown,
        "annotation_sheet": sheet, "mention_scores": _mentions(case.source_id, sheet["rows"]),
        "projection_seconds": {"records": record_projection, "traces": trace_projection},
    }
