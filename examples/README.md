# Examples

Minimal runs that demonstrate the library with file as the shared data model: config, run loop, and analysis.

**Run from the repository root** after installing the library (`pip install -e .` in the doagent repo). The demos import `doagent` and show how to use it as a library.

```bash
python -m examples.gridworld.run [config.yaml]
python -m examples.push.run
python -m examples.minimal.run
```

Each demo uses the **public API** only: `Session`, `RunConfig`, `make_env`, `RunReporter`, and `doagent.analysis`.

## What each example does


| Example            | Description                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| ------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **gridworld** | Four agents explore a grid; shared data stores discovered cells. Session with file as shared data model and optional **participation registry** (openness: register/deregister when agents leave or rejoin in the energy model). Analysis: provenance, traceability, **causal attribution** (fits discovery), interpretability. The bundled `config.yaml` and notebooks set per-agent `metadata.explanation` so runs can show **Level 2** (explicit rationale) alongside **Level 1** transitions without rationale. |
| **push**      | Two agents in a PettingZoo MPE push scenario. Session with file as shared data model, then analysis: provenance, traceability, interpretability (no attribution — push has no discovery semantics). Agent metadata injects decision rationale text into `agent_update` records, demonstrating interpretability Level 2 without leaving the Session API boundary. Requires `pettingzoo[mpe]`, `mpe2`, `pygame`.                                                                                                                     |
| **minimal**  | Smallest Session-based run (in-memory as shared data model) for quick sanity checks.                                                                                                                                                                                                                                                                                                                                                                                                                                               |


When the session uses file as the shared data model, output lives under `output/<run_id>/`: `records/`, `metadata.json`, and `analysis/<category>/` for analysis artefacts. The demos call analysis with `write_output=True`, so the library writes analysis artefacts into each category folder. **Use only the analysis tools that fit your scenario.** The current modules are an expandable demonstration set of what DOAgent analysis enables (see main README [Analysis](../README.md#analysis) and `doagent.analysis` package docstring).

## Config alternatives



### Topology (who sees which records)

In your config, set `scenario.topology` (or the top-level `topology` key, depending on how the example reads it):

- **Centralised** — every agent may read every author. A decision stays with the agent who made it. A message with no recipient list is limited only by who may read that author.
  ```yaml
  topology:
    mode: "centralised"
  ```
- **Peer-to-peer** — each agent sees messages from itself and from listed peers. A decision stays with the agent who made it.
  ```yaml
  topology:
    mode: "peer_to_peer"
    visibility:
      agent_0: ["agent_1", "agent_2"]
      agent_1: ["agent_0"]
      agent_2: ["agent_0"]
  ```
  - **Federated** — a hub aggregates and redistributes. Set `hub_id` in the session config. The hub reads messages, then calls `session.record_update` so leaves can read the summary.
  ```yaml
  topology:
    mode: "federated"
    hub_id: "hub"
  ```

Gridworld reads topology from `scenario.topology` in `examples/gridworld/config.yaml`.

### Storage (shared data model)

- **File as shared data model (for demos and analysis)** - use `shared_data.type: "file"` and set `scenario_name` and `output_base`. The library creates `output_base/<run_id>/`, `records/`, and `metadata.json`.
- **Mongo as shared data model** - use `shared_data.type: "mongo"` and set `scenario_name` and `output_base`; optionally `shared_data.uri` (default `mongodb://localhost:27017`). The library creates `output_base/<run_id>/` and `metadata.json` (with `mongo_uri` and `mongo_database`); records are stored in MongoDB. Run_id-based analysis resolves from metadata and reads from Mongo. Requires `pymongo`.
- **In-memory as shared data model** - `shared_data.type: "memory"` for single-run experiments; no posterior analysis by `run_id` after the session ends.
- **NoOp -** `shared_data.type: "noop"` for baseline/dry runs (no persistence).



### Logging level

In `run_config`, set `logging_level` to 0, 1, or 2 to control how much is recorded (e.g. agent_update, outcome, trace, provenance). Level 2 enables full attribution for analysis.

### Participation (openness)

When your scenario has agents that join or leave (e.g. gridworld energy model), set `participation: True` in the session config so the session gets a **participation registry** (`session.participation_registry`). In the run loop, call `session.register_participant(agent_id, capabilities=[...])` when an agent joins and `session.deregister_participant(agent_id)` when they leave. Those calls also append `participation` records. Use `session.visible_participants(agent_id)` for who is in **from that agent’s topology view** (not the global acting set). Gridworld demo does this when `scenario.participation.energy_model` is true in the YAML.

Agents read shared map cells from messages with `session.decision_context(aid, kinds=["message", "agent_update"], summarise=build_shared_map)` (see `examples/gridworld/session.py`). The hub summary is the agent update in that list.

### Optional topology hooks (Python config only)

YAML sets `mode` and `visibility`. To replace the default join/leave behaviour, pass callables on the config dict:

```python
from doagent.core.topology import mesh_on_membership_change, relay_join_leave_as_hub

config["topology"]["on_membership_change"] = mesh_on_membership_change  # peer-to-peer full mesh
config["topology"]["on_hub_membership"] = relay_join_leave_as_hub        # federated: hub repeats join/leave
```

Defaults and field meanings: `[guides/doa-principles.md](../guides/doa-principles.md)`.

## Experiments

Paper evaluation and comparison runners live under `experiments/`.
For example, failure attribution: `experiments/attribution/` and
`python -m experiments.runners.attribution_comparison`.
