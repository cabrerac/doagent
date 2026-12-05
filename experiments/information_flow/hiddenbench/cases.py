"""Load the three pinned HiddenBench deals without exposing their answer keys."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

REVISION = "1e3c25b1fd798c6717f4df0463edd3825c8e37f9"
DATA = Path(__file__).with_name("pilot_cases.json")
PLAYERS = ("p1", "p2", "p3", "p4")
_CASES = ((2, "evacuation_north_hill"), (31, "weather_sensor_deployment"), (5, "baker_2010"))
_DIGEST = "27a5dc1bcfe0fc20abd22ceebd2e1a69baa39f7f407b41a7380daf03e9a79281"


@dataclass(frozen=True)
class Deal:
    """Keep the original public instructions, voting options and four allocated packets."""

    description: str
    options: tuple[str, ...]
    shared: tuple[str, ...]
    packets: tuple[str, ...]

    def reset(self) -> dict:
        """Return the common instructions and options as each player's starting observation."""
        return {p: {"description": self.description, "options": list(self.options)} for p in PLAYERS}


@dataclass(frozen=True)
class Case:
    """Keep evaluator metadata separate from the deal passed to the players."""

    label: str
    source_id: int
    name: str
    correct_answer: str
    deal: Deal


def _strings(row: dict, key: str) -> tuple[str, ...]:
    values = row.get(key)
    if not isinstance(values, list) or not values:
        raise ValueError(f"{key} must be a nonempty list")
    if not all(isinstance(s, str) and s.strip() for s in values):
        raise ValueError(f"{key} must contain nonempty strings")
    return tuple(values)


def load_cases(path: Path = DATA) -> tuple[Case, ...]:
    """Select the three pilot cases from the bundled subset or a local benchmark file.

    Args:
        path: Path to a HiddenBench JSON array.

    Returns:
        Cases in pilot order, with neutral labels.

    Raises:
        ValueError: A selected case is missing, duplicated or malformed.
        OSError: The file cannot be read.
    """
    rows = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("Expected an array of HiddenBench cases")
    result = []
    selected = []
    for i, (number, name) in enumerate(_CASES, start=1):
        matches = [r for r in rows if type(r.get("id")) is int and r["id"] == number]
        if len(matches) != 1 or matches[0].get("name") != name:
            raise ValueError(f"Expected exactly one case {number} named {name}")
        row = matches[0]
        options = _strings(row, "possible_answers")
        packets = _strings(row, "hidden_information")
        if len(options) < 2 or len(set(options)) != len(options) or row.get("correct_answer") not in options:
            raise ValueError(f"Invalid options or answer key for case {number}")
        if len(packets) != len(PLAYERS):
            raise ValueError(f"Expected four private packets for case {number}")
        if not isinstance(row.get("description"), str) or not row["description"].strip():
            raise ValueError(f"No description for case {number}")
        deal = Deal(row["description"], options, _strings(row, "shared_information"), packets)
        result.append(Case(f"case-{i}", number, name, row["correct_answer"], deal))
        selected.append(row)
    canonical = json.dumps(selected, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    if hashlib.sha256(canonical.encode()).hexdigest() != _DIGEST:
        raise ValueError(f"Case content differs from the pinned HiddenBench revision {REVISION}")
    return tuple(result)


def fact_texts(packet: str) -> tuple[str, ...]:
    """Separate the benchmark's bulleted facts while retaining their candidate headings.

    Args:
        packet: One original public or private packet.

    Returns:
        Ordered statements for the same audience as the original packet.
    """
    if "\n-" not in packet:
        return (packet,)
    heading = ""
    facts = []
    for line in packet.splitlines():
        line = line.strip()
        if line.startswith("-"):
            facts.append(f"{heading}\n{line}".strip())
        elif line:
            heading = line
    return tuple(facts)
