"""Session-based API for transparent DOAgent usage.

Users create a Session, wrap their env, create agents, and run their loop.
Recording happens internally.

Supports all three DOA principles:
- Shared-data model: records, adapters, trace, deduplication.
- Decentralisation: topology-filtered record access via visible_records().
- Openness: documented interfaces, extensible agents/policies.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Union
from uuid import uuid4

from ..interface.shared_data import ReadScope, SharedDataAdapter
from ..records import INITIAL_STATE_ID, DecisionRequest, SimpleRecord, shown_ids
from ._internal.local_view import LocalViews
from ._internal.record_writer import RecordWriter, StateHashFn, default_state_hash, _serializable
from ._internal.trace_collector import _TraceCollector, merge_reasoning
from .participation import InMemoryParticipationRegistry, ParticipationRecord
from .run_config import RunConfig
from .topology import Topology, TopologyConfig
from .topology.membership import make_default_membership_hook
from .topology.hub import snapshot_hub_roster

_DEDUP_DEFAULT = object()
"""Sentinel to distinguish 'not provided' from explicit None (opt-out)."""


_OMITTED = object()
"""Sentinel for a decide() call that passes no observation."""


def _create_run_folders_and_metadata(
    output_base: str | Path,
    scenario_name: str,
    *,
    storage_type: str = "file",
    records_dir_name: str = "records",
    mongo_uri: Optional[str] = None,
) -> tuple[str, Path, Optional[Path]]:
    """Create output_base/run_id/ and metadata.json.

    File storage also creates a records subfolder.
    SQLite storage names a store file in that run folder.
    Returns the run_id, the run path, and the records path or store path if there is one.
    """
    output_base = Path(output_base)
    run_id = f"{scenario_name}_run_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid4().hex[:8]}"
    run_path = output_base / run_id
    run_path.mkdir(parents=True, exist_ok=True)
    metadata: Dict[str, Any] = {
        "run_id": run_id,
        "scenario_name": scenario_name,
        "storage_type": storage_type,
        "metadata_schema_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    records_path: Optional[Path] = None
    if storage_type == "file":
        records_path = run_path / records_dir_name
        records_path.mkdir(parents=True, exist_ok=True)
        metadata["records_dir"] = records_dir_name
    elif storage_type == "sqlite":
        records_path = run_path / "store.sqlite"
        metadata["sqlite_path"] = "store.sqlite"
    elif storage_type == "mongo":
        metadata["mongo_uri"] = mongo_uri or "mongodb://localhost:27017"
        metadata["mongo_database"] = run_id
    metadata_path = run_path / "metadata.json"
    with metadata_path.open("w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2, sort_keys=True)
    return run_id, run_path, records_path


# ---------------------------------------------------------------------------
# Env adapter: extracts (observations, rewards, done) from step result
# ---------------------------------------------------------------------------

StepAdapter = Callable[[Any], Dict[str, Any]]
"""Callable: raw step result -> {"observations": ..., "rewards": ..., "done": ...}"""


def _auto_adapt_step_result(result: Any) -> Dict[str, Any]:
    """Try common env conventions to extract observations, rewards, done."""
    if isinstance(result, dict):
        if "observations" in result:
            return {
                "observations": result["observations"],
                "rewards": result.get("rewards", {}),
                "done": result.get("done", result.get("terminations", {})),
            }

    if hasattr(result, "observations") and hasattr(result, "rewards"):
        return {
            "observations": result.observations,
            "rewards": result.rewards,
            "done": getattr(result, "terminations", getattr(result, "done", {})),
        }

    if isinstance(result, tuple):
        if len(result) >= 3:
            return {
                "observations": result[0],
                "rewards": result[1],
                "done": result[2],
            }

    raise TypeError(
        f"Cannot auto-detect step result shape ({type(result).__name__}). "
        "Provide an adapter to session.wrap_env(): "
        "adapter=lambda result: {'observations': ..., 'rewards': ..., 'done': ...}"
    )


# ---------------------------------------------------------------------------
# Wrapped environment
# ---------------------------------------------------------------------------

class WrappedEnv:
    """Env wrapper that records outcomes and traces on step() transparently."""

    def __init__(
        self,
        env: Any,
        record_writer: RecordWriter,
        env_actor: str,
        adapter: Optional[StepAdapter] = None,
    ) -> None:
        self._env = env
        self._record_writer = record_writer
        self._env_actor = env_actor
        self._adapter = adapter or _auto_adapt_step_result
        self._prev_outcome_id: str = INITIAL_STATE_ID
        self._round_id: int = 0
        self._agent_update_ids: Dict[str, str] = {}

    def reset(self, **kwargs: Any) -> Dict[str, Any]:
        """Reset the underlying env and store one observation record per agent.

        Each record is written by the environment and addressed to that agent.
        The observations are still returned to the caller.

        Returns:
            The observations, keyed by agent id.
        """
        self._prev_outcome_id = INITIAL_STATE_ID
        self._round_id = 0
        self._agent_update_ids = {}
        result = self._env.reset(**kwargs)
        if isinstance(result, tuple) and len(result) == 2:
            observations = dict(result[0])
        elif isinstance(result, dict):
            observations = dict(result)
        else:
            observations = result
        if isinstance(observations, dict):
            self._record_writer.on_addressed_observations(
                observations=observations,
                round_id=0,
                env_actor=self._env_actor,
            )
        return observations

    def step(self, actions: Dict[str, Any]) -> Dict[str, Any]:
        """Step the env and record the outcome, its traces, and one observation per agent.

        The combined outcome is unchanged.
        Each observation record is addressed to one agent.
        The records of one step are stored together.

        Args:
            actions: The action of each agent, keyed by agent id.

        Returns:
            The observations, rewards, and done flags taken from the step result.
        """
        self._round_id += 1
        raw_result = self._env.step(actions)
        extracted = self._adapter(raw_result)

        with self._record_writer.grouped():
            self._record_writer.on_addressed_observations(
                observations=extracted["observations"],
                round_id=self._round_id,
                env_actor=self._env_actor,
            )
            outcome_id = self._record_writer.on_outcome_and_traces(
                round_id=self._round_id,
                actions=actions,
                rewards=extracted["rewards"],
                observations=extracted["observations"],
                done=extracted.get("done"),
                agent_update_ids=dict(self._agent_update_ids),
                prev_outcome_id=self._prev_outcome_id,
                env_actor=self._env_actor,
                agent_ids=list(self._agent_update_ids.keys()),
            )
        self._prev_outcome_id = outcome_id
        self._agent_update_ids = {}
        return extracted

    def render(self) -> None:
        render_fn = getattr(self._env, "render", None)
        if callable(render_fn):
            render_fn()

    @property
    def agents(self) -> list[str]:
        return list(getattr(self._env, "agents", []))

    def _register_agent_update(self, agent_id: str, record_id: str) -> None:
        """Called by SessionAgent after decide() to register the update id."""
        self._agent_update_ids[agent_id] = record_id


# ---------------------------------------------------------------------------
# Wrapped agent
# ---------------------------------------------------------------------------

class SessionAgent:
    """Agent wrapper that records decisions transparently on decide()."""

    def __init__(
        self,
        agent_id: str,
        policy: Callable[..., Dict[str, Any]],
        record_writer: RecordWriter,
        wrapped_env: WrappedEnv,
        *,
        goal: str = "default",
        payload_type: Optional[str] = None,
        tools: Optional[Dict[str, Callable[..., Any]]] = None,
        visible_records: Optional[Callable[..., List[SimpleRecord]]] = None,
    ) -> None:
        self._agent_id = agent_id
        self._policy = policy
        self._record_writer = record_writer
        self._env = wrapped_env
        self._goal = goal
        self._payload_type = payload_type
        self._tools: Dict[str, Callable[..., Any]] = tools or {}
        self._visible_records = visible_records

    @property
    def agent_id(self) -> str:
        return self._agent_id

    def decide(
        self,
        observation: Any = _OMITTED,
        round_id: int = 1,
        *,
        inputs: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Call the policy, record the decision, and return the response.

        Pass an observation or inputs to keep the previous behaviour.
        Call decide with only a round to read the records this agent may see.
        The policy receives a copy of those records.
        At logging levels 1 and 2 the library records the ids of those records.
        The stored decision does not keep a copy of their content.
        The decision itself is readable only by this agent.
        A response that carries a message stores that message for its recipients.

        Args:
            observation: The env observation for this agent.
                Omit it, and omit inputs, to read the store.
            round_id: Current round number.
            inputs: Structured inputs for the request, used directly when given.
                A policy can then receive keys such as observation and shared_map.
                This overrides both the observation and the store.

        Returns:
            A dict with the chosen action and the full policy response.

        Raises:
            RuntimeError: If the store is requested and this agent cannot read it.
        """
        shown_now: Optional[List[str]] = None
        if inputs is not None:
            request_inputs = _serializable(inputs)
        elif observation is _OMITTED:
            if self._visible_records is None:
                raise RuntimeError("This agent cannot read the store.")
            shown = list(self._visible_records(self._agent_id))
            shown_now = [record.id for record in shown]
            request_inputs = {"records": [_record_view(record) for record in shown]}
        else:
            request_inputs = {"observation": _serializable(observation)}
        request: DecisionRequest = {
            "id": f"req-{self._agent_id}-{round_id}-{uuid4()}",
            "actor": self._agent_id,
            "goal": self._goal,
            "context": {"round": round_id},
            "inputs": request_inputs,
        }

        collector: Optional[_TraceCollector] = None
        if self._tools:
            collector = _TraceCollector()
            request["tools"] = {
                name: collector.wrap(name, fn)
                for name, fn in self._tools.items()
            }

        response = dict(self._policy(request))

        if collector and collector.steps:
            policy_reasoning = response.get("reasoning")
            merged = merge_reasoning(policy_reasoning, collector.to_dict())
            if merged is not None:
                response["reasoning"] = merged

        response_clean = {
            k: v for k, v in response.items()
            if k not in ("provenance", "accountability")
        }
        request_clean = {k: v for k, v in request.items() if k != "tools"}
        if shown_now is not None:
            request_clean = dict(request_clean)
            request_clean["inputs"] = {}
            local_knowledge: Dict[str, Any] = {}
        else:
            local_knowledge = request_inputs
        decision = {"request": request_clean, "response": response_clean}

        record_id = self._record_writer.on_agent_decide(
            agent_id=self._agent_id,
            local_knowledge=local_knowledge,
            decision=decision,
            response=response,
            payload_type=self._payload_type,
            sources=shown_now,
            audience=[self._agent_id],
            message=response.get("message"),
            recipients=response.get("recipients"),
            round_id=round_id,
        )
        self._env._register_agent_update(self._agent_id, record_id)

        action = response.get("choice", {}).get("action")
        return {"action": action, "response": response}

    def call_policy(
        self,
        inputs: Dict[str, Any],
        round_id: int,
    ) -> Dict[str, Any]:
        """Call the policy and return its response without storing a decision.

        Args:
            inputs: Request inputs for this call.
            round_id: Round number passed to the policy.

        Returns:
            The policy response.
        """
        request: DecisionRequest = {
            "id": f"req-{self._agent_id}-{round_id}-{uuid4()}",
            "actor": self._agent_id,
            "goal": self._goal,
            "context": {"round": round_id},
            "inputs": inputs,
        }
        return dict(self._policy(request))


# ---------------------------------------------------------------------------
# Session
# ---------------------------------------------------------------------------

class Session:
    """DOAgent session, configured once and then run transparently.

    Config-driven usage (recommended):

        session = Session.from_config({
            "shared_data": {"type": "memory"},
            "topology": {"mode": "centralised"},
            "policies": {
                "my_policy": "my_project.policies:create_my_policy",
            },
        })
        env = session.wrap_env(make_env(create_fn, width=10))
        agents = session.create_agents(agent_configs)

        env.reset(seed=42)
        for round_id in range(1, rounds + 1):
            actions = {}
            for agent_id, agent in agents.items():
                result = agent.decide(round_id=round_id)
                actions[agent_id] = result["action"]
            env.step(actions)

        outcomes = session.inspect("outcome")
        session.close()

    Programmatic usage:

        session = Session(shared_data, run_config)
        env = session.wrap_env(my_env)
        agents = session.create_agents(configs, registry)
    """

    def __init__(
        self,
        shared_data: SharedDataAdapter,
        run_config: RunConfig | None = None,
        *,
        topology: TopologyConfig | None = None,
        visibility: Optional[Dict[str, List[str]]] = None,
        hub_id: str = "hub",
        agent_write_fn: Optional[Callable[..., None]] = None,
        state_hash_fn: Any = _DEDUP_DEFAULT,
        run_id: Optional[str] = None,
        run_path: Optional[str] = None,
        participation_registry: Optional[Any] = None,
        on_membership_change: Optional[Callable[..., Dict[str, List[str]]]] = None,
        on_hub_membership: Optional[Callable[..., Any]] = None,
    ) -> None:
        self._shared_data = shared_data
        self._config = run_config or RunConfig()
        self._topology = topology or TopologyConfig()
        _topology_mode(self._topology.mode)
        self._visibility = {
            key: list(peers) for key, peers in (visibility or {}).items()
        }
        self._on_membership_change = (
            on_membership_change
            or make_default_membership_hook(self._visibility)
        )
        self._on_hub_membership = on_hub_membership or snapshot_hub_roster
        self._hub_id = hub_id
        self._run_id = run_id
        self._run_path = run_path
        self._participation_registry = participation_registry
        resolved_hash_fn: Optional[StateHashFn] = (
            default_state_hash if state_hash_fn is _DEDUP_DEFAULT else state_hash_fn
        )
        self._record_writer = RecordWriter(
            shared_data,
            self._config,
            agent_write_fn=agent_write_fn,
            state_hash_fn=resolved_hash_fn,
            visibility_rules=self._visibility_rules,
        )
        self._views = LocalViews(shared_data) if LocalViews.supported(shared_data) else None
        self._wrapped_env: Optional[WrappedEnv] = None
        self._policy_registry: Optional[Any] = None

    @property
    def run_id(self) -> Optional[str]:
        """Run identifier when this session has an output folder.

        Set for file-backed sessions with a scenario_name, None otherwise.
        """
        return self._run_id

    @property
    def run_path(self) -> Optional[str]:
        """Path to the run folder, output_base/run_id, or None if there is none."""
        return self._run_path

    @property
    def topology_mode(self) -> str:
        """Topology mode as a string (e.g. "centralised", "federated")."""
        return self._topology.mode.value

    @property
    def hub_id(self) -> str:
        """Hub agent identifier for federated topology."""
        return self._hub_id

    @property
    def participation_registry(self) -> Optional[Any]:
        """Participation registry for open join and leave, if one is configured.

        Supports the openness principle.
        None when not configured.
        """
        return self._participation_registry

    @staticmethod
    def _resolve_agent_id(agent_or_id: Any) -> str:
        """Resolve an agent id from a string, mapping, or object."""
        if isinstance(agent_or_id, str):
            if not agent_or_id:
                raise ValueError("agent_id must be a non-empty string")
            return agent_or_id
        if isinstance(agent_or_id, dict):
            agent_id = agent_or_id.get("id") or agent_or_id.get("agent_id")
            if isinstance(agent_id, str) and agent_id:
                return agent_id
        agent_id = getattr(agent_or_id, "agent_id", None)
        if isinstance(agent_id, str) and agent_id:
            return agent_id
        agent_id = getattr(agent_or_id, "id", None)
        if isinstance(agent_id, str) and agent_id:
            return agent_id
        raise ValueError("agent_or_id must be a string or provide 'agent_id'/'id'")

    def register_participant(
        self,
        agent_or_id: Any,
        *,
        capabilities: Optional[List[str]] = None,
        resource_limits: Optional[Dict[str, float]] = None,
        metadata: Optional[Dict[str, str]] = None,
    ) -> None:
        """Register a participant using Session-level API.

        Accepts an agent id, a dict holding agent_id or id, or an object with either attribute.
        The session turns it into a participation record for the configured registry.
        It also appends a participation event to the shared data model.
        """
        registry = self._participation_registry
        if registry is None:
            raise RuntimeError(
                "Participation registry is not configured. Set participation=True "
                "or provide participation_registry in Session.from_config()."
            )
        record = ParticipationRecord(
            agent_id=self._resolve_agent_id(agent_or_id),
            capabilities=list(capabilities or []),
            resource_limits=dict(resource_limits or {}),
            metadata=metadata,
        )
        registry.register(record)
        self._record_writer.on_participation(
            agent_id=record.agent_id,
            event="join",
            capabilities=record.capabilities,
            resource_limits=record.resource_limits,
            metadata=record.metadata,
        )
        self._apply_membership_map("join", record.agent_id)
        self._publish_hub_membership("join", record.agent_id)

    def deregister_participant(self, agent_or_id: Any) -> None:
        """Deregister a participant by agent id or agent-like object.

        Appends a leave event to the shared data model.
        Advertised capabilities are copied from the registry when it has them.
        """
        registry = self._participation_registry
        if registry is None:
            raise RuntimeError(
                "Participation registry is not configured. Set participation=True "
                "or provide participation_registry in Session.from_config()."
            )
        agent_id = self._resolve_agent_id(agent_or_id)
        existing = registry.get(agent_id)
        registry.deregister(agent_id)
        self._record_writer.on_participation(
            agent_id=agent_id,
            event="leave",
            capabilities=list(existing.capabilities) if existing else [],
            resource_limits=dict(existing.resource_limits) if existing else {},
            metadata=existing.metadata if existing else None,
        )
        self._apply_membership_map("leave", agent_id)
        self._publish_hub_membership("leave", agent_id)

    def _apply_membership_map(self, event: str, agent_id: str) -> None:
        """Update the peer-to-peer visibility map after join/leave.

        Centralised and federated ignore the map.
        Peer-to-peer uses the configured hook.
        By default, agents listed in the topology keep their YAML links.
        Only an unnamed agent is meshed with current members.
        """
        if self._topology.mode != Topology.PEER_TO_PEER:
            return
        hook = self._on_membership_change
        members: List[str] = []
        registry = self._participation_registry
        if registry is not None:
            members = [rec.agent_id for rec in registry.list()]
        self._visibility = hook(event, agent_id, members, self._visibility)
        self._record_writer.on_visibility_change()

    def _visibility_rules(self) -> Dict[str, Any]:
        """Return the topology settings that decide who may read whom now."""
        mode = _topology_mode(self._topology.mode)
        rules: Dict[str, Any] = {"topology": mode.value}
        if mode == Topology.PEER_TO_PEER:
            rules["peers"] = {key: list(peers) for key, peers in self._visibility.items()}
        elif mode == Topology.FEDERATED:
            rules["hub_id"] = self._hub_id
        return rules

    def _publish_hub_membership(self, event: str, agent_id: str) -> None:
        """In federated mode, ask the hub hook what extra records to write."""
        if self._topology.mode != Topology.FEDERATED:
            return
        registry = self._participation_registry
        members: List[Dict[str, Any]] = []
        if registry is not None:
            for rec in registry.list():
                members.append({
                    "agent_id": rec.agent_id,
                    "capabilities": list(rec.capabilities),
                    "resource_limits": dict(rec.resource_limits),
                    **({"metadata": dict(rec.metadata)} if rec.metadata else {}),
                })
        writes = self._on_hub_membership(event, agent_id, members, self._hub_id)
        for write in writes or []:
            self._record_writer.on_participation(
                agent_id=write.get("actor", self._hub_id),
                event=write["event"],
                capabilities=write.get("capabilities"),
                resource_limits=write.get("resource_limits"),
                metadata=write.get("metadata"),
                members=write.get("members"),
                member_id=write.get("member_id"),
            )

    def visible_participants(self, agent_id: str) -> List[Dict[str, Any]]:
        """Return who is currently in, as seen by one agent.

        Membership is rebuilt from the participation records this agent may read.
        The filter is the same as in visible_records.
        Join and leave events are replayed in order.
        For a federated leaf agent, a hub roster event replaces the view.
        """
        records = self.visible_records(agent_id, kind="participation")
        state: Dict[str, Dict[str, Any]] = {}
        for rec in records:
            event = rec.payload.get("event")
            if event == "roster":
                state = {}
                for member in rec.payload.get("members") or []:
                    mid = member.get("agent_id")
                    if mid:
                        state[mid] = dict(member)
            elif event in ("join", "update"):
                mid = rec.payload.get("member_id") or rec.actor
                entry: Dict[str, Any] = {
                    "agent_id": mid,
                    "capabilities": list(rec.payload.get("capabilities") or []),
                    "resource_limits": dict(rec.payload.get("resource_limits") or {}),
                }
                if rec.payload.get("metadata"):
                    entry["metadata"] = dict(rec.payload["metadata"])
                state[mid] = entry
            elif event == "leave":
                mid = rec.payload.get("member_id") or rec.actor
                state.pop(mid, None)
        return list(state.values())

    def close(self) -> None:
        """Flush buffered shared data if the adapter supports it.

        File storage writes its JSONL files once here.
        SQLite storage closes its database connection here.
        """
        flush = getattr(self._shared_data, "flush", None)
        if callable(flush):
            flush()
        close = getattr(self._shared_data, "close", None)
        if callable(close):
            close()

    def __enter__(self) -> "Session":
        """Return this session for a with-block.

        Returns:
            The session itself.
        """
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        """Close the session when the with-block ends.

        Args:
            exc_type:
                Exception type if the block failed.
            exc:
                Exception instance if the block failed.
            tb:
                Traceback if the block failed.

        Returns:
            False.
        """
        self.close()
        return False

    def inspect(self, kind: str) -> List[Any]:
        """Inspect records produced during the run, by kind.

        Outcomes, traces, and agent decisions can all be read back after a run.

        Args:
            kind: Record kind, such as "outcome", "trace", "agent_update", "participation", or "visibility".

        Returns:
            List of records of that kind.

        Examples:

            outcomes = session.inspect("outcome")
            traces = session.inspect("trace")
            decisions = session.inspect("agent_update")
            membership = session.inspect("participation")
        """
        return list(self._shared_data.listen(kind))

    @classmethod
    def from_config(cls, config: Dict[str, Any]) -> "Session":
        """Build a Session from a config dict.

        Adapter construction stays internal.
        Every config key is optional:

        - shared_data: {"type": "memory"|"file"|"sqlite"|"mongo"|"noop"}.
          File storage takes "path" or a scenario_name.
          SQLite storage takes "path" or a scenario_name.
          Mongo storage takes "uri" or "mongo_uri".
          Add a scenario_name to have the run_id and metadata.json created.
        - scenario_name: str, for example "gridworld" or "push".
          With file, sqlite, or mongo storage, this creates the run_id, the output folder, and metadata.json.
        - output_base: str, default "./output".
          Base directory for run folders when scenario_name is set.
        - run_config: {"logging_level": 0|1|2}.
        - topology: a mode of "centralised", "peer_to_peer", or "federated", plus a visibility map.
          It also accepts "on_membership_change" and "on_hub_membership".
        - policies: {name: entry_point_or_callable, ...}.
        - participation: bool, default False.
          If True, the session gets an in-memory participation registry.
        - participation_registry: a registry instance, which overrides participation: True.
        - hub_id: str, default "hub".
        - state_hash_fn: callable for deduplication, default default_state_hash.

        Raises:
            ValueError: If the storage type or the topology mode is unknown, or a storage setting is missing.
        """
        topo_cfg = config.get("topology") or {}
        topology = TopologyConfig(mode=_topology_mode(topo_cfg.get("mode") or "centralised"))
        from .adapters import InMemorySharedData, FileSharedData, NoOpSharedData, SqliteSharedData

        sd_cfg = config.get("shared_data") or {}
        sd_type = (sd_cfg.get("type") or "memory").lower()
        scenario_name = config.get("scenario_name")
        output_base = config.get("output_base", "./output")
        run_id: Optional[str] = None
        run_path: Optional[str] = None

        if sd_type == "memory":
            shared_data: SharedDataAdapter = InMemorySharedData()
        elif sd_type == "file":
            if scenario_name:
                _run_id, _run_path, records_path = _create_run_folders_and_metadata(
                    output_base, scenario_name, storage_type="file"
                )
                run_id = _run_id
                run_path = str(_run_path)
                shared_data = FileSharedData(records_path)
            else:
                path = sd_cfg.get("path")
                if not path:
                    raise ValueError(
                        "shared_data.type 'file' requires either shared_data.path or scenario_name in config"
                    )
                shared_data = FileSharedData(path)
        elif sd_type == "sqlite":
            if scenario_name:
                _run_id, _run_path, db_path = _create_run_folders_and_metadata(
                    output_base, scenario_name, storage_type="sqlite"
                )
                run_id = _run_id
                run_path = str(_run_path)
                shared_data = SqliteSharedData(db_path)
            else:
                path = sd_cfg.get("path")
                if not path:
                    raise ValueError(
                        "shared_data.type 'sqlite' requires either shared_data.path or scenario_name in config"
                    )
                shared_data = SqliteSharedData(path)
        elif sd_type == "mongo":
            if scenario_name:
                mongo_uri = sd_cfg.get("uri") or sd_cfg.get("mongo_uri") or "mongodb://localhost:27017"
                _run_id, _run_path, _ = _create_run_folders_and_metadata(
                    output_base, scenario_name, storage_type="mongo", mongo_uri=mongo_uri
                )
                run_id = _run_id
                run_path = str(_run_path)
                try:
                    from pymongo import MongoClient
                    from .adapters import MongoSharedData
                except ImportError as e:
                    raise ImportError("shared_data.type 'mongo' requires pymongo. pip install pymongo") from e
                client = MongoClient(mongo_uri)
                try:
                    client.server_info()
                except Exception as conn_err:
                    err_name = type(conn_err).__name__
                    if "ServerSelection" in err_name or "Connection" in err_name or "Timeout" in err_name:
                        raise ValueError(
                            f"MongoDB is not running or not reachable at {mongo_uri}. "
                            "Start MongoDB (e.g. start the mongod service), or use storage 'file' in your config."
                        ) from conn_err
                    raise
                shared_data = MongoSharedData(client[run_id])
            else:
                uri = sd_cfg.get("uri") or sd_cfg.get("mongo_uri")
                database = sd_cfg.get("database") or sd_cfg.get("db")
                if not uri or not database:
                    raise ValueError(
                        "shared_data.type 'mongo' with no scenario_name requires shared_data.uri and shared_data.database"
                    )
                try:
                    from pymongo import MongoClient
                    from .adapters import MongoSharedData
                except ImportError as e:
                    raise ImportError("shared_data.type 'mongo' requires pymongo. pip install pymongo") from e
                client = MongoClient(uri)
                try:
                    client.server_info()
                except Exception as conn_err:
                    err_name = type(conn_err).__name__
                    if "ServerSelection" in err_name or "Connection" in err_name or "Timeout" in err_name:
                        raise ValueError(
                            f"MongoDB is not running or not reachable at {uri}. "
                            "Start MongoDB (e.g. start the mongod service) or fix the URI."
                        ) from conn_err
                    raise
                shared_data = MongoSharedData(client[database])
        elif sd_type == "noop":
            shared_data = NoOpSharedData()
        else:
            raise ValueError(
                f"shared_data.type must be 'memory', 'file', 'sqlite', 'mongo', or 'noop'; got {sd_type!r}"
            )

        rc_cfg = config.get("run_config") or {}
        level = rc_cfg.get("logging_level", 2)
        run_config = RunConfig(logging_level=level)

        visibility = topo_cfg.get("visibility") or None
        on_membership_change = topo_cfg.get("on_membership_change")
        on_hub_membership = topo_cfg.get("on_hub_membership")
        hub_id = config.get("hub_id", "hub")
        state_hash_fn = config.get("state_hash_fn", _DEDUP_DEFAULT)

        part_registry: Optional[Any] = config.get("participation_registry")
        if part_registry is None and config.get("participation") is True:
            part_registry = InMemoryParticipationRegistry()

        session = cls(
            shared_data,
            run_config,
            topology=topology,
            visibility=visibility,
            hub_id=hub_id,
            state_hash_fn=state_hash_fn,
            run_id=run_id,
            run_path=run_path,
            participation_registry=part_registry,
            on_membership_change=on_membership_change,
            on_hub_membership=on_hub_membership,
        )

        policies_cfg = config.get("policies") or {}
        if policies_cfg:
            from ..env import _resolve_entry_point
            from ._internal.policy import PolicyRegistry

            registry = PolicyRegistry()
            for name, entry_point in policies_cfg.items():
                factory = _resolve_entry_point(entry_point)
                registry.register(name, factory)
            session._policy_registry = registry

        return session

    def wrap_env(
        self,
        env: Any,
        *,
        env_actor: str = "env",
        adapter: Optional[StepAdapter] = None,
    ) -> WrappedEnv:
        """Wrap a user environment for transparent recording."""
        self._wrapped_env = WrappedEnv(
            env, self._record_writer, env_actor, adapter=adapter,
        )
        return self._wrapped_env

    def create_agents(
        self,
        configs: list[Dict[str, Any]],
        registry: Any = None,
        *,
        goal: str = "default",
        payload_type: Optional[str] = None,
    ) -> Dict[str, SessionAgent]:
        """Create wrapped agents from configs and a PolicyRegistry.

        Each config is a dict with:

        - "id": str, the agent identifier.
        - "policy": dict, the policy name and its params.
        - "metadata": dict, optional, for example {"explanation": "..."} for interpretability.
        - "reads": dict, optional, limits on what decide reads from the store.
          "kinds" is a list of record kinds, and "last_n" keeps only the most recent records.
          Without it, the agent reads every record it may see.

        If registry is None, the session uses the one built by from_config.
        Config-driven setups therefore need no policy registry of their own.
        """
        if self._wrapped_env is None:
            raise RuntimeError("Call session.wrap_env() before create_agents().")
        effective_registry = registry or self._policy_registry
        if effective_registry is None:
            raise RuntimeError(
                "No policy registry available. Pass one explicitly or "
                "include 'policies' in the config given to Session.from_config()."
            )
        agents: Dict[str, SessionAgent] = {}
        for config in configs:
            agent_id = config["id"]
            policy = effective_registry.create(config["policy"])
            metadata = config.get("metadata", {})
            if metadata:
                policy = _wrap_policy_with_metadata(policy, metadata)
            agent_tools = config.get("tools") or {}
            limits = _read_limits(config.get("reads"))
            agents[agent_id] = SessionAgent(
                agent_id=agent_id,
                policy=policy,
                record_writer=self._record_writer,
                wrapped_env=self._wrapped_env,
                goal=goal,
                payload_type=payload_type,
                tools=agent_tools,
                visible_records=(
                    partial(self.decision_context, **limits) if limits else self.visible_records
                ),
            )
        return agents

    def record_decision(
        self,
        agent_id: str,
        observation: Any,
        response: Dict[str, Any],
        round_id: int,
        *,
        goal: str = "default",
        payload_type: Optional[str] = None,
    ) -> str:
        """Record a decision made externally (e.g. multiprocessing workers).

        Registers the agent_update on the wrapped env.
        The next call to env.step then includes it in the outcome and trace records.
        """
        obs = _serializable(observation)
        request: Dict[str, Any] = {
            "id": f"req-{agent_id}-{round_id}-{uuid4()}",
            "actor": agent_id,
            "goal": goal,
            "context": {"round": round_id},
            "inputs": {"observation": obs},
        }
        response_clean = {
            k: v for k, v in response.items()
            if k not in ("provenance", "accountability")
        }
        decision = {"request": request, "response": response_clean}
        local_knowledge = {"observation": obs}

        record_id = self._record_writer.on_agent_decide(
            agent_id=agent_id,
            local_knowledge=local_knowledge,
            decision=decision,
            response=response,
            payload_type=payload_type,
            audience=[agent_id],
            message=response.get("message"),
            recipients=response.get("recipients"),
            round_id=round_id,
        )
        if self._wrapped_env is not None:
            self._wrapped_env._register_agent_update(agent_id, record_id)
        return record_id

    def repeat_decision(
        self,
        agent: SessionAgent,
        decision_id: str,
        *,
        withhold: Optional[Sequence[str]] = None,
        add: Optional[Sequence[str]] = None,
        times: int = 1,
    ) -> List[str]:
        """Run one decision again with records withheld or added.

        The original shown records stay the same except for that named set.
        The original input and the changed input are each run times times.
        Nothing after that decision is run again.
        Each result is stored and points at the original decision.

        Args:
            agent: The agent that made the original decision.
            decision_id: Id of the decision to repeat.
            withhold: Record ids to remove from the shown set.
            add: Record ids to include in the changed set.
            times: How many times to run each input.

        Returns:
            The ids of the stored repeats, baseline then changed, for each time.

        Raises:
            ValueError: If times is below 1, or the decision has no shown records.
            KeyError: If the decision or an added record is not in the store.
        """
        if isinstance(times, bool) or not isinstance(times, int) or times < 1:
            raise ValueError("times must be an integer of at least 1")
        original = self._shared_data.read(decision_id)
        if original is None:
            raise KeyError(decision_id)
        shown = shown_ids(original, self._shared_data.read) or []
        if not shown:
            raise ValueError("the decision has no shown records to repeat")
        withheld = set(withhold or [])
        changed = [record_id for record_id in shown if record_id not in withheld]
        for record_id in add or []:
            if record_id not in changed:
                changed.append(record_id)
        request = (original.payload.get("decision") or {}).get("request") or {}
        round_id = (request.get("context") or {}).get("round", 1)
        level = self._config.logging_level
        stored: List[str] = []
        for index in range(times):
            for variant, record_ids in (("original", shown), ("changed", changed)):
                response = agent.call_policy(
                    {"records": [_record_view(self._require_record(record_id)) for record_id in record_ids]},
                    round_id,
                )
                stored.append(self._store_repeat(
                    agent_id=agent.agent_id,
                    decision_id=decision_id,
                    variant=variant,
                    shown_ids=record_ids,
                    withhold=list(withhold or []),
                    add=list(add or []),
                    response=response,
                    round_id=round_id,
                    index=index,
                    level=level,
                ))
        return stored

    def _require_record(self, record_id: str) -> SimpleRecord:
        """Return one stored record.

        Raises:
            KeyError: If the id is not in the store.
        """
        record = self._shared_data.read(record_id)
        if record is None:
            raise KeyError(record_id)
        return record

    def _store_repeat(
        self,
        *,
        agent_id: str,
        decision_id: str,
        variant: str,
        shown_ids: Sequence[str],
        withhold: Sequence[str],
        add: Sequence[str],
        response: Dict[str, Any],
        round_id: int,
        index: int,
        level: int,
    ) -> str:
        """Store one repeat and return its id."""
        from ._internal.record_helpers import new_record
        from ..records import new_accountability, new_provenance
        from .run_config import should_include_provenance_accountability

        provenance = {}
        accountability: Dict[str, Any] = {}
        if should_include_provenance_accountability(level):
            provenance = new_provenance(agent=agent_id, sources=[decision_id])
            provenance["derived_from"] = [decision_id]
            accountability = new_accountability(owner=agent_id)
        response_clean = {
            key: value
            for key, value in response.items()
            if key not in ("provenance", "accountability")
        }
        record = new_record(
            actor=agent_id,
            kind="decision_repeat",
            payload={
                "original_id": decision_id,
                "variant": variant,
                "shown": list(shown_ids),
                "withhold": list(withhold),
                "add": list(add),
                "response": _serializable(response_clean),
                "round": round_id,
                "index": index,
            },
            provenance=provenance,
            accountability=accountability,
            audience=[agent_id],
        )
        self._shared_data.write(record)
        return record.id

    def record_update(
        self,
        agent_id: str,
        local_knowledge: Dict[str, Any],
        *,
        payload_type: Optional[str] = None,
    ) -> str:
        """Record a non-decision update (e.g. hub summary in federated topology)."""
        record_id = self._record_writer.on_agent_decide(
            agent_id=agent_id,
            local_knowledge=local_knowledge,
            decision={},
            response={},
            payload_type=payload_type,
        )
        return record_id

    def visible_records(
        self,
        agent_id: str,
        kind: Optional[str] = None,
    ) -> List[SimpleRecord]:
        """Return the records one agent may read.

        The topology decides which authors the agent may read.

        - CENTRALISED: every author.
        - PEER_TO_PEER: the agent itself and its visible peers, taken from the live visibility map.
          Join and leave update that map through on_membership_change.
          By default, named agents keep their YAML links.
          Only an agent absent from the topology file is meshed with the current members.
        - FEDERATED: the hub, plus decisions and messages the reader wrote.
          A leaf learns who is present from the hub.
          The hub itself may read every author.

        A record with an audience is then kept only for its author and the agents in that audience.
        The audience applies in every topology, and the hub must be named like any other agent.
        An audience never shows a record to an agent that may not read its author.

        Args:
            agent_id: Id of the agent that reads.
            kind: Record kind to select.
                Omit it to read every kind.

        Returns:
            The records that agent may read.
        """
        return self._read_visible(agent_id, None if kind is None else (kind,), None)

    def _read_visible(
        self,
        agent_id: str,
        kinds: Optional[tuple[str, ...]],
        last_n: Optional[int],
    ) -> List[SimpleRecord]:
        """Return the visible records of some kinds, or the most recent of them.

        The agent's local view is brought up to date first.
        A store without positions is read in full instead.
        """
        if last_n == 0:
            return []
        if self._views is not None:
            return self._views.read(self._read_scope(agent_id), kinds=kinds, last_n=last_n)
        if kinds is not None and len(kinds) == 1:
            records = list(self._shared_data.listen(kinds[0]))
        else:
            records = [
                record for record in self._shared_data.list()
                if kinds is None or record.kind in kinds
            ]
        return _last(self._records_visible_to(agent_id, records), last_n)

    def visible_page(
        self,
        agent_id: str,
        *,
        kind: Optional[str] = None,
        limit: int = 100,
        cursor: Optional[str] = None,
    ) -> tuple[List[SimpleRecord], Optional[str]]:
        """Return one page of the records one agent may read.

        Topology and audience rules apply before the page is filled.
        A page is shorter than limit only when no more visible records exist.
        Pass the returned cursor back to read the next page.
        A missing cursor means no later visible record remains.

        Args:
            agent_id: Id of the agent that reads.
            kind: Record kind to select.
                Omit it to read every kind.
            limit: Maximum number of visible records in the page.
            cursor: Cursor from the previous page.
                Omit it to start at the first visible record.

        Returns:
            The page, and the next cursor.

        Raises:
            ValueError: If limit or cursor is not valid.
        """
        from .adapters._page import check_limit

        check_limit(limit)
        adapter_cursor, skip = _decode_visible_cursor(cursor)
        collected: List[SimpleRecord] = []
        while True:
            batch, next_adapter = self._shared_data.page(
                kind=kind, limit=limit, cursor=adapter_cursor,
            )
            visible_offsets = [
                offset
                for offset, record in enumerate(batch)
                if offset >= skip and self._records_visible_to(agent_id, [record])
            ]
            for offset in visible_offsets:
                collected.append(batch[offset])
                if len(collected) == limit:
                    resume_skip = offset + 1
                    if self._has_visible_after(
                        agent_id, kind, limit, adapter_cursor, resume_skip, batch, next_adapter,
                    ):
                        return collected, _encode_visible_cursor(adapter_cursor, resume_skip)
                    return collected, None
            if next_adapter is None:
                return collected, None
            adapter_cursor = next_adapter
            skip = 0

    def _has_visible_after(
        self,
        agent_id: str,
        kind: Optional[str],
        limit: int,
        adapter_cursor: Optional[str],
        skip: int,
        batch: List[SimpleRecord],
        next_adapter: Optional[str],
    ) -> bool:
        """Return whether a later visible record remains after this page."""
        for record in batch[skip:]:
            if self._records_visible_to(agent_id, [record]):
                return True
        cursor = next_adapter
        while cursor is not None:
            later, cursor = self._shared_data.page(kind=kind, limit=limit, cursor=cursor)
            if any(self._records_visible_to(agent_id, [record]) for record in later):
                return True
        return False

    def _records_visible_to(
        self,
        agent_id: str,
        records: List[SimpleRecord],
    ) -> List[SimpleRecord]:
        """Keep the records one agent may read, by topology and then by audience."""
        scope = self._read_scope(agent_id)
        return [record for record in records if scope.allows(record)]

    def _read_scope(self, agent_id: str) -> ReadScope:
        """Return the authors one agent may read now, from the topology."""
        mode = self._topology.mode
        if mode == Topology.PEER_TO_PEER:
            peers = self._visibility.get(agent_id) or []
            return ReadScope(agent_id, tuple(sorted({agent_id, *peers})))
        if mode == Topology.FEDERATED and agent_id != self._hub_id:
            return ReadScope(agent_id, (self._hub_id,), ("agent_update", "message"))
        return ReadScope(agent_id)

    def decision_context(
        self,
        agent_id: str,
        *,
        kinds: Optional[Union[str, Sequence[str]]] = None,
        last_n: Optional[int] = None,
        summarise: Optional[Callable[[List[SimpleRecord]], Any]] = None,
    ) -> Any:
        """Context this agent may use for the next decision.

        Same visibility rules as visible_records.
        Optional filters, which can be combined:

        - kinds: one kind, or a list of kinds.
          Omit to include every kind.
        - last_n: keep only the last N records after that filter.
        - summarise: a function from the record list to any value, such as one that merges map updates.
          Omit to return the records.

        This shapes what the agent may read.
        """
        if last_n is not None and last_n < 0:
            raise ValueError("last_n must be >= 0")
        if isinstance(kinds, str):
            kinds = (kinds,)
        if type(self).visible_records is Session.visible_records:
            wanted = None if kinds is None else tuple(sorted(set(kinds)))
            records = self._read_visible(agent_id, wanted, last_n)
        else:
            # A subclass that narrows visible_records narrows this too.
            if kinds is not None and len(kinds) == 1:
                records = self.visible_records(agent_id, kind=kinds[0])
            else:
                records = [
                    record for record in self.visible_records(agent_id)
                    if kinds is None or record.kind in kinds
                ]
            records = _last(records, last_n)
        if summarise is not None:
            return summarise(records)
        return records

    @property
    def shared_data(self) -> SharedDataAdapter:
        """Direct access to the shared data adapter (for advanced use)."""
        return self._shared_data

    @property
    def topology(self) -> TopologyConfig:
        """The configured topology."""
        return self._topology


def _topology_mode(mode: Any) -> Topology:
    """Return the topology for a mode name, in any letter case.

    Raises:
        ValueError: If the name is not a known topology mode.
    """
    try:
        return Topology(str(getattr(mode, "value", mode)).lower())
    except ValueError:
        known = ", ".join(repr(item.value) for item in Topology)
        raise ValueError(f"topology mode must be one of {known}. Got {mode!r}") from None


def _encode_visible_cursor(adapter_cursor: Optional[str], skip: int) -> str:
    """Return an opaque cursor for the next visible page."""
    import base64

    payload = json.dumps(
        {"c": adapter_cursor, "s": skip},
        separators=(",", ":"),
    ).encode("ascii")
    return base64.urlsafe_b64encode(payload).decode("ascii")


def _decode_visible_cursor(cursor: Optional[str]) -> tuple[Optional[str], int]:
    """Return the adapter cursor and skip count stored for a visible page.

    Raises:
        ValueError: If the cursor is not a cursor this session returned.
    """
    import base64

    if cursor is None:
        return None, 0
    if not isinstance(cursor, str) or not cursor:
        raise ValueError("cursor is not valid")
    try:
        payload = json.loads(base64.urlsafe_b64decode(cursor.encode("ascii")))
        adapter_cursor = payload["c"]
        skip = payload["s"]
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError("cursor is not valid") from exc
    if adapter_cursor is not None and not isinstance(adapter_cursor, str):
        raise ValueError("cursor is not valid")
    if isinstance(skip, bool) or not isinstance(skip, int) or skip < 0:
        raise ValueError("cursor is not valid")
    return adapter_cursor, skip


def _record_view(record: SimpleRecord) -> Dict[str, Any]:
    """Return a copy of the fields of a record that a policy may read."""
    return {
        "id": record.id,
        "actor": record.actor,
        "kind": record.kind,
        "timestamp": record.timestamp,
        "payload": _serializable(record.payload),
        "audience": list(record.audience),
    }


def _last(records: List[SimpleRecord], last_n: Optional[int]) -> List[SimpleRecord]:
    """Return the most recent records, or every record when last_n is None."""
    if last_n is None:
        return records
    return records[-last_n:] if last_n > 0 else []


def _read_limits(reads: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Return the read limits of one agent config, checked.

    Raises:
        ValueError: If a key is unknown, kinds is not a list of names, or last_n is below 1.
    """
    if not reads:
        return {}
    unknown = set(reads) - {"kinds", "last_n"}
    if unknown:
        raise ValueError(f"unknown reads settings: {sorted(unknown)}")
    kinds = reads.get("kinds")
    if kinds is not None and (
        not isinstance(kinds, (list, tuple))
        or not kinds
        or not all(isinstance(kind, str) for kind in kinds)
    ):
        raise ValueError("reads.kinds must be a list of record kinds")
    last_n = reads.get("last_n")
    if last_n is not None and (
        isinstance(last_n, bool) or not isinstance(last_n, int) or last_n < 1
    ):
        raise ValueError("reads.last_n must be an integer of at least 1")
    limits: Dict[str, Any] = {}
    if kinds is not None:
        limits["kinds"] = tuple(kinds)
    if last_n is not None:
        limits["last_n"] = last_n
    return limits


def _wrap_policy_with_metadata(
    policy: Callable[..., Dict[str, Any]],
    metadata: Dict[str, Any],
) -> Callable[..., Dict[str, Any]]:
    """Inject explanation metadata into policy responses.

    Provenance and accountability come from the configured logging level.
    """
    explanation = metadata.get("explanation")
    if explanation is None:
        return policy

    def wrapped(request: Any) -> Dict[str, Any]:
        response = dict(policy(request))
        if "explanation" not in response:
            response["explanation"] = explanation
        return response
    return wrapped
