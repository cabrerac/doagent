"""Capture one Hidden Profile session for the recording baselines."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import json
from pathlib import Path

from experiments.information_flow.hidden_profile.rules import (
    DEFAULT_CONFIG,
    HiddenProfileConfig,
)
from experiments.information_flow.hidden_profile.run_doagent import run_session
from experiments.information_flow.recording import AgentAction, RunCapture, ShownObservation


def capture_run(
    seed: int,
    output_base: str | Path,
    config: HiddenProfileConfig = DEFAULT_CONFIG,
    allocation: Mapping[str, Sequence[str]] | None = None,
) -> tuple[RunCapture, dict[str, list[dict[str, object]]]]:
    """Play one session and return its capture and exported records.

    Args:
        seed: Deal seed.
        output_base: Directory for the session files.
        config: Hidden profile configuration.
        allocation: Optional private facts already assigned to each agent.

    Returns:
        The capture, and the exported session records.
    """
    run = run_session(
        seed,
        logging_level=1,
        output_base=output_base,
        config=config,
        allocation=allocation,
    )
    records = json.loads(run.records_path.read_text(encoding="utf-8"))
    return capture_from_records(records, config), records


def capture_from_records(
    records: Mapping[str, Sequence[Mapping[str, object]]],
    config: HiddenProfileConfig = DEFAULT_CONFIG,
    agents: tuple[str, ...] | None = None,
) -> RunCapture:
    """Copy observations and actions out of exported session records.

    Args:
        records: Exported session records.
        config: Hidden profile configuration.
        agents: Agent identifiers to keep, in order.
            Defaults to the configuration agents.

    Returns:
        The capture used to build the baselines.
    """
    observations = []
    for row in records.get("observation") or ():
        payload = row.get("payload")
        if not isinstance(payload, Mapping):
            continue
        observation = payload.get("observation")
        if not isinstance(observation, Mapping):
            continue
        held = []
        for item in observation.get("held_facts") or ():
            if isinstance(item, Mapping) and item.get("fact_id"):
                held.append(str(item["fact_id"]))
        received = []
        for item in observation.get("received") or ():
            if isinstance(item, Mapping) and item.get("fact_id"):
                received.append(str(item["fact_id"]))
        audience = tuple(str(item) for item in row.get("audience") or ())
        agent_id = audience[0] if audience else str(row.get("actor"))
        observations.append(
            ShownObservation(
                agent_id=agent_id,
                round_index=int(payload["round"]),
                phase=str(observation.get("phase")),
                held_fact_ids=tuple(held),
                received_fact_ids=tuple(received),
                audience=audience,
                belief=_belief_tuple(observation.get("belief")),
            )
        )
    actions = []
    for row in records.get("agent_update") or ():
        payload = row.get("payload")
        if not isinstance(payload, Mapping):
            continue
        decision = payload.get("decision")
        if not isinstance(decision, Mapping):
            continue
        request = decision.get("request")
        response = decision.get("response")
        if not isinstance(request, Mapping) or not isinstance(response, Mapping):
            continue
        context = request.get("context")
        choice = response.get("choice")
        if not isinstance(context, Mapping) or not isinstance(choice, Mapping):
            continue
        action = choice.get("action")
        if not isinstance(action, Mapping):
            continue
        recipients = tuple(str(item) for item in action.get("recipients") or ())
        fact_id = action.get("fact_id")
        option = action.get("option")
        actions.append(
            AgentAction(
                agent_id=str(row.get("actor")),
                round_index=int(context["round"]),
                kind=str(action.get("kind")),
                fact_id=None if fact_id is None else str(fact_id),
                recipients=recipients,
                option=None if option is None else str(option),
            )
        )
    fact_ids = tuple(fact.fact_id for fact in config.facts)
    roster = config.agents if agents is None else agents
    return RunCapture(
        roster,
        fact_ids,
        tuple(observations),
        tuple(actions),
        config.options,
    )


def _belief_tuple(value: object) -> tuple[float, ...]:
    """Return stored chances, or an empty tuple when none were stored."""
    if not isinstance(value, (tuple, list)):
        return ()
    numbers = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            return ()
        numbers.append(float(item))
    return tuple(numbers)
