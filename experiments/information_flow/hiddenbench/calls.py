"""Account for player, replay, control and judge calls without logging credentials."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from time import perf_counter

from examples._shared.llm_client import LLMClient, LLMResponse
from experiments.information_flow.model_trace import limit_kind

from .game import scripted_reply


def fake_client(*, model: str, messages: list, temperature: float) -> LLMResponse:
    """Return a scripted player answer or an abstaining judge without external I/O."""
    prompt = messages[0]["content"]
    try:
        view = json.loads(prompt)
    except ValueError:
        view = {}
    if isinstance(view, dict) and "phase" in view and "player" in view:
        output = scripted_reply(prompt)
        if view["phase"] != "discussion":
            output = json.dumps({"option": output, "reason": "I choose the first listed option."})
    else:
        output = '{"kind":"unknown"}'
    return LLMResponse(output, "fake", model, model, {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0})


class BudgetExceeded(RuntimeError):
    """Indicate that the next call would exceed the configured budget."""


@dataclass
class CallMeter:
    """Keep usage and timing for every attempted call, including failed provider requests."""

    client: LLMClient
    limit: int
    journal: Path
    entries: list[dict] = field(default_factory=list, init=False)

    def caller(self, role: str, model: str, temperature: float, game: str) -> Callable[[str], str]:
        """Bind the model settings and game label without adding text to the prompt."""
        def call(prompt: str) -> str:
            if len(self.entries) >= self.limit:
                raise BudgetExceeded(f"Call budget of {self.limit} exhausted")
            entry = {"number": len(self.entries) + 1, "game": game, "role": role,
                     "requested_model": model, "temperature": temperature,
                     "input_bytes": len(prompt.encode("utf-8"))}
            start = perf_counter()
            try:
                response = self.client(model=model, messages=[{"role": "user", "content": prompt}],
                                       temperature=temperature)
                entry.update(status="ok", provider=response.provider, response_model=response.response_model,
                             usage=response.usage, output_bytes=len(response.text.encode("utf-8")))
                return response.text
            except Exception as exc:
                entry.update(status="failed", failure=limit_kind(exc) or type(exc).__name__)
                raise RuntimeError(f"{role} call failed for {game}: {entry['failure']}") from None
            finally:
                entry["seconds"] = perf_counter() - start
                self.entries.append(entry)
                with self.journal.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(entry) + "\n")
        return call


def totals(entries: list[dict]) -> dict:
    """Sum actual calls, elapsed provider time and reported token counts by role."""
    grouped = {}
    for entry in entries:
        row = grouped.setdefault(entry["role"], {"calls": 0, "failed": 0, "seconds": 0.0,
                                                 "reported_tokens": 0, "calls_without_usage": 0,
                                                 "input_bytes": 0, "output_bytes": 0})
        row["calls"] += 1
        row["failed"] += int(entry["status"] != "ok")
        row["seconds"] += entry["seconds"]
        row["input_bytes"] += entry["input_bytes"]
        row["output_bytes"] += entry.get("output_bytes", 0)
        if "total_tokens" in entry.get("usage", {}):
            row["reported_tokens"] += entry["usage"]["total_tokens"]
        else:
            row["calls_without_usage"] += 1
    return grouped
