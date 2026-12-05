"""Play one four-player discussion and capture three independent views of the run."""

from __future__ import annotations

import json
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from uuid import uuid4

from doagent import Session
from doagent.records import SimpleRecord
from experiments.information_flow.model_trace import reject_record_ids

from .cases import PLAYERS, Deal, fact_texts


@dataclass
class GameRun:
    """Keep the session export, actual calls and evaluator events apart."""

    records: list[dict]
    calls: list[dict]
    events: list[dict]


class _GameSession(Session):
    """Supply only the deal and discussion as decision inputs."""

    def visible_records(self, agent_id: str, kind: str | None = None) -> list[SimpleRecord]:
        """Apply normal audience rules and omit stored decisions from the next prompt."""
        visible = super().visible_records(agent_id, kind)
        if kind is not None:
            return visible
        return [r for r in visible if r.kind in ("observation", "fact", "message")]


def scripted_reply(prompt: str) -> str:
    """Share a held fact or return a valid vote without a model call.

    Args:
        prompt: The exact JSON input seen by this player.

    Returns:
        An utterance or a voting option.
    """
    view = json.loads(prompt)
    if view["phase"] == "discussion":
        if view["player"] == "p2":
            return "I have nothing to add."
        return view["facts"][-1]
    return view["options"][0]


def parse_vote(output: str, options: list[str]) -> tuple[str, str | None]:
    """Read a listed option or a JSON vote with a short stated reason."""
    if output.strip() in options:
        return output.strip(), None
    try:
        value = json.loads(output)
    except ValueError:
        value = None
    if isinstance(value, dict) and value.get("option") in options:
        reason = value.get("reason")
        if isinstance(reason, str) and reason.strip():
            return value["option"], reason.strip()
    raise ValueError("The reply must vote for a listed option")


VOTE_INSTRUCTION = 'Vote privately. Return only JSON with "option" (one exact option) and "reason" (one sentence).'


def _policy_factory(rounds: int, reply: Callable[[str], str], calls: list[dict], instructed: bool):
    def policy(request):
        actor = request["actor"]
        round_id = request["context"]["round"]
        phase = "pre" if round_id == 0 else "post" if round_id == rounds + 1 else "discussion"
        records = request["inputs"]["records"]
        observation, = (r["payload"]["observation"] for r in records if r["kind"] == "observation")
        view = {
            "player": actor, "round": round_id, "phase": phase, **observation,
            "facts": [r["payload"]["text"] for r in records if r["kind"] == "fact"],
            "messages": [{"speaker": r["actor"], "text": r["payload"]["text"]}
                         for r in records if r["kind"] == "message"],
        }
        if instructed:
            view["instruction"] = ("Write one discussion message to the group."
                                   if phase == "discussion" else VOTE_INSTRUCTION)
        prompt = json.dumps(view, ensure_ascii=False)
        reject_record_ids(prompt)
        output = reply(prompt)
        if not isinstance(output, str) or not output.strip():
            raise ValueError("The reply must be nonempty text")
        reject_record_ids(output)
        calls.append({"turn": len(calls) + 1, "speaker": actor, "phase": phase,
                      "prompt": prompt, "output": output})
        response = {"choice": {"action": output}, "phase": phase}
        if phase == "discussion":
            response.update(message=output, recipients=list(PLAYERS))
        else:
            option, reason = parse_vote(output, observation["options"])
            response["choice"]["action"] = option
            if reason is not None:
                response["explanation"] = reason
                calls[-1].update(option=option, reason=reason)
        return response

    return lambda params: policy


@contextmanager
def player_session(deal: Deal, rounds: int, reply: Callable[[str], str], calls: list[dict],
                   *, instructed: bool = False):
    """Open the same player policies for an original game or a replay of saved inputs."""
    if type(rounds) is not int or rounds < 1:
        raise ValueError("rounds must be a positive integer")
    session = _GameSession.from_config({
        "shared_data": {"type": "memory"},
        "run_config": {"logging_level": 1},
        "policies": {"player": _policy_factory(rounds, reply, calls, instructed)},
    })
    try:
        env = session.wrap_env(deal)
        agents = session.create_agents([{"id": p, "policy": {"name": "player"}} for p in PLAYERS])
        yield session, agents, env
    finally:
        session.close()


def play(deal: Deal, *, rounds: int = 1, reply: Callable[[str], str] = scripted_reply,
         instructed: bool = False) -> GameRun:
    """Deal the packets, take private votes, play ordered turns and take final private votes.

    Args:
        deal: Public instructions and private packets without an answer key.
        rounds: Number of complete four-speaker discussion rounds.
        reply: Function receiving the player's actual prompt and returning a vote or utterance.
        instructed: Add the model response format to the captured prompt.

    Returns:
        Session records, prompt traces and a separate chronological game ledger.

    Raises:
        ValueError: The round count or a player's reply is invalid.
    """
    calls: list[dict] = []
    events: list[dict] = []
    with player_session(deal, rounds, reply, calls, instructed=instructed) as (session, agents, env):
        env.reset()
        allocations = [(s, PLAYERS) for s in deal.shared]
        allocations.extend((packet, (p,)) for p, packet in zip(PLAYERS, deal.packets, strict=True))
        for packet, audience in allocations:
            for text in fact_texts(packet):
                session.shared_data.write(SimpleRecord(
                    id=str(uuid4()), timestamp=datetime.now(timezone.utc).isoformat(),
                    actor="env", kind="fact", payload={"text": text}, audience=list(audience),
                ))
                events.append({"kind": "deal", "recipients": list(audience), "text": text})
        for round_id in range(rounds + 2):
            for player in PLAYERS:
                result = agents[player].decide(round_id=round_id)
                action = result["action"]
                if 1 <= round_id <= rounds:
                    events.append({"kind": "speech", "speaker": player, "round": round_id,
                                   "recipients": list(PLAYERS), "text": action})
                else:
                    events.append({"kind": "vote", "voter": player, "option": action,
                                   "phase": "pre" if round_id == 0 else "post"})
                    if "explanation" in result["response"]:
                        events[-1]["reason"] = result["response"]["explanation"]
        return GameRun([asdict(r) for r in session.shared_data.list()], calls, events)
