"""Account for player, replay, control and judge calls without logging credentials."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from time import perf_counter, sleep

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


class ProviderCallFailed(RuntimeError):
    """Report a failed provider attempt without exposing the request or response body."""

    def __init__(self, entry: dict, reason: str) -> None:
        self.details = {k: entry[k] for k in (
            "number", "request", "attempt", "role", "game", "requested_model",
            "seconds", "failure", "diagnostic",
        )}
        super().__init__(f"{entry['game']} {entry['role']} attempt {entry['number']}: {reason}")


def _is_timeout(exc: Exception) -> bool:
    if isinstance(exc, TimeoutError) or getattr(exc, "status_code", None) in (408, 504):
        return True
    try:
        from openai import APITimeoutError
    except ImportError:
        return False
    return isinstance(exc, APITimeoutError)


def _diagnostic(exc: Exception, timed_out: bool, failure: str) -> dict:
    """Extract useful error categories without copying arbitrary provider strings."""
    status = getattr(exc, "status_code", None)
    detail = {"exception": type(exc).__name__}
    if exc.__cause__ is not None:
        detail["cause_type"] = type(exc.__cause__).__name__
    if type(status) is int and 100 <= status <= 599:
        detail["http_status"] = status
    code = getattr(exc, "code", None)
    if code in ("model_not_found", "invalid_model", "unsupported_value", "unsupported_parameter",
                "context_length_exceeded", "invalid_api_key", "insufficient_quota", "rate_limit_exceeded",
                "invalid_request_error", "invalid_value"):
        detail["provider_code"] = code
    param = getattr(exc, "param", None)
    if param in ("model", "temperature", "messages", "max_tokens", "max_completion_tokens", "response_format"):
        detail["parameter"] = param
    text = str(exc).casefold()
    if timed_out:
        reason = "Timeout waiting for the provider. No model reply was received."
    elif code in ("model_not_found", "invalid_model") or "invalid model name" in text:
        reason = "The provider rejected the model ID. Check the proxy model list."
    elif status in (401, 403):
        reason = "The provider denied access. Check the credential and model permissions."
    elif failure == "context_limit" or code == "context_length_exceeded":
        reason = "The request exceeds the provider's context limit."
    elif failure == "rate_limit":
        reason = "The provider rate limit was reached."
    elif status == 400:
        reason = "The provider rejected the request. Check the model ID and parameters."
    elif isinstance(exc, ConnectionError) or failure == "APIConnectionError":
        reason = "Could not connect to the provider. Check the VM connection and proxy endpoint."
    elif status in (500, 502, 503):
        reason = "The provider reported a server error."
    else:
        reason = "The model call failed without a recognized cause."
    detail["reason"] = reason
    return detail


@dataclass
class CallMeter:
    """Keep usage and timing for every attempted call, including failed provider requests."""

    client: LLMClient
    limit: int
    journal: Path
    timeout_retries: int = 1
    progress: Callable[[str], None] | None = None
    entries: list[dict] = field(default_factory=list, init=False)

    def __post_init__(self):
        if type(self.timeout_retries) is not int or self.timeout_retries not in (0, 1):
            raise ValueError("timeout_retries must be zero or one")

    def notify(self, message: str) -> None:
        """Send a progress line if a listener was supplied."""
        if self.progress is not None:
            self.progress(message)

    def _record(self, entry: dict, start: float) -> None:
        entry["seconds"] = perf_counter() - start
        self.entries.append(entry)
        with self.journal.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry) + "\n")

    def caller(self, role: str, model: str, temperature: float, game: str) -> Callable[[str], str]:
        """Bind the model settings and game label without adding text to the prompt."""
        def call(prompt: str) -> str:
            request = len(self.entries) + 1
            attempt = 0
            while True:
                if len(self.entries) >= self.limit:
                    raise BudgetExceeded(f"{game} {role}: call budget of {self.limit} exhausted")
                attempt += 1
                number = len(self.entries) + 1
                entry = {"number": number, "request": request, "attempt": attempt, "game": game, "role": role,
                         "requested_model": model, "temperature": temperature, "input_bytes": len(prompt.encode())}
                label = f"{game} {role} | attempt {number}/{self.limit} (try {attempt})"
                self.notify(f"{label} starting")
                start = perf_counter()
                try:
                    response = self.client(model=model, messages=[{"role": "user", "content": prompt}],
                                           temperature=temperature)
                    entry.update(status="ok", provider=response.provider, response_model=response.response_model,
                                 usage=response.usage, output_bytes=len(response.text.encode()))
                    cached = getattr(response, "cached", None)
                    if cached is not None:
                        entry["cached"] = cached
                except KeyboardInterrupt:
                    entry.update(status="interrupted", failure="KeyboardInterrupt")
                    self._record(entry, start)
                    self.notify(f"{label} interrupted after {entry['seconds']:.1f}s")
                    raise
                except Exception as exc:
                    timed_out = _is_timeout(exc)
                    failure = limit_kind(exc) or type(exc).__name__
                    detail = _diagnostic(exc, timed_out, failure)
                    retry = timed_out and attempt <= self.timeout_retries and number < self.limit
                    if timed_out:
                        detail["retry"] = ("scheduled" if retry else "budget exhausted" if number >= self.limit
                                           else "retry limit reached")
                    entry.update(status="failed", failure=failure, diagnostic=detail)
                    self._record(entry, start)
                    reason = " ".join(f"{k}={v}" for k, v in detail.items() if k != "reason")
                    reason += f" | {detail['reason']}"
                    self.notify(f"{label} failed after {entry['seconds']:.1f}s: {reason}")
                    if not retry:
                        raise ProviderCallFailed(entry, reason) from None
                else:
                    if entry.get("cached"):
                        reason = "The proxy returned a cached reply. A fresh reply is required."
                        entry.update(status="failed", failure="cached_reply",
                                     diagnostic={"exception": "CachedReply", "reason": reason})
                        self._record(entry, start)
                        self.notify(f"{label} failed after {entry['seconds']:.1f}s: {reason}")
                        raise ProviderCallFailed(entry, reason)
                    self._record(entry, start)
                    self.notify(f"{label} ok after {entry['seconds']:.1f}s")
                    return response.text
                self.notify(f"{game} {role} | retrying the same request in 1s")
                sleep(1)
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
