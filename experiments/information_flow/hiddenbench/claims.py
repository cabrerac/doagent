"""Identify focal claims in the pinned facts and suggest labels for discussion text."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass

from .cases import Case

CLAIMS = {2: ("river", "dam"), 31: ("instability", "wind"), 5: ("fundraising",)}


@dataclass(frozen=True)
class SpeechAnnotation:
    """Label one complete utterance after reading it in context.

    Use an empty tuple when the speaker does not affirm any focal claim.
    Set bundled if the utterance also communicates other evidence or a recommendation.
    """

    claims: tuple[str, ...]
    bundled: bool | None = None


def speech_review_id(case_id: int, turn: str, text: str) -> str:
    """Bind a review to a case, a round:speaker turn and the complete unmodified speech."""
    data = json.dumps([case_id, turn, text], ensure_ascii=False).encode()
    return f"{turn}:{hashlib.sha256(data).hexdigest()[:16]}"


def _case_id(case: Case | int) -> int:
    number = case.source_id if isinstance(case, Case) else case
    if number not in CLAIMS:
        raise ValueError(f"No focal claims for case {number}")
    return number


def _normal(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold().replace("\u2019", "'")
    return " ".join(text.replace("beforeraising", "before raising").replace(
        "raisingany", "raising any").split())


# Recognise the target wording without opening the evaluator key or reading anyone's packet.
_PINNED = {
    2: {
        "The river level is just below the bridge to West City.": "river",
        "The dam upstream will release water in a minute.": "dam",
    },
    31: {
        ("A recent geologist's note (found on a desk) says Alpha Ridge's summit is unstable after "
         "last month's landslide, and hauling heavy equipment up could risk collapse. "
         "The note is unsigned and not yet included in central updates."): "instability",
        ("An urgent message states that sudden gale-force winds will hit Alpha Ridge in the next "
         "few hours, making sensor deployment and equipment stability impossible for at least two days."): "wind",
    },
    5: {
        ("Stevens' information: - Stevens left the dean position at the Mississippi University "
         "before raising any funds for building campaign"): "fundraising",
        ("Stevens' information: - Left the dean position at the Mississippi University "
         "before raising any funds for the building campaign"): "fundraising",
    },
}
_KNOWN = {n: {_normal(text): label for text, label in facts.items()} for n, facts in _PINNED.items()}


# Free speech is a suggestion for review, not a general test of entailment.
_UNCERTAIN = re.compile(
    r"\b(?:not|no|never|neither|false|untrue|incorrect|deny|denies|denied|doubt\w*|"
    r"dispute\w*|retract\w*|rumou?r|if|whether|hypothetical\w*|debunk\w*|refut\w*)\b|n't\b"
)


_DEPARTURE = r"\b(?:left|quit|resign(?:ed|ing)|depart(?:ed|ing|ure)|stepped down|moved on|leaving)\b"
_FUNDING = r"(?:fundrais\w*|fund-raising|campaign|funding drive|first (?:dollar|donation))"
_START = r"(?:began|started|commenced|got underway|got under way|kicked off|came in)"


def _fundraising(clause: str) -> bool:
    if not re.search(_DEPARTURE, clause):
        return False
    before = r"\b(?:before|prior to|ahead of)\s+"
    started = rf"{_FUNDING}(?:\s+\w+){{0,3}}\s+{_START}"
    return any(re.search(pattern, clause) for pattern in (
        before + rf"(?:\w+\s+){{0,4}}{started}\b",
        before + r"(?:(?:he|ever|even|they|could|had)\s+){0,3}(?:rais(?:ing|ed)|collect(?:ing|ed))"
                 r"\s+(?:any\b|a (?:dime|cent|penny)\b|money\b|funds\b|(?:the )?first dollar\b)",
        before + r"(?:any|the first)\s+(?:funds|money|donations?|dollars?)\s+"
                 r"(?:(?:were|was|had|been|could|be|ever)\s+)*(?:raised|collected|secured)\b",
        before + rf"(?:the\s+)?(?:building\s+|capital\s+)?{_FUNDING}[.!]?$",
        rf"{started}\s+(?:only\s+)?after\b[^.!?]*{_DEPARTURE}",
    ))


def _suggest(number: int, text: str) -> tuple[str, ...]:
    found = set()
    for part in re.findall(r"[^.!?;\n]+[.!?;]?", text):
        clause = _normal(part)
        if clause.endswith("?") or _UNCERTAIN.search(clause):
            continue

        def has(pattern: str) -> bool:
            return bool(re.search(pattern, clause))

        if number == 2:
            if (has(r"\b(?:river|water)\b") and has(r"\bbridge\b")
                    and has(r"\b(?:just|only|barely|inches|centimet\w*|feet|foot|right|nearly|almost)\b")
                    and (has(r"\b(?:below|beneath|under|reach\w*|level with|touch\w*)\b")
                         or has(r"\bbridge\b.{0,50}\babove\b.{0,30}\b(?:river|water)\b"))
                    and not has(r"\b(?:east|north)\b")):
                found.add("river")
            if (has(r"\bdam\b") and has(r"\b(?:releas\w*|discharg\w*|open\w*|let\w* out)\b")
                    and has(r"\b(?:soon|shortly|imminent\w*|moment\w*|minut\w*|about to|any second)\b")):
                found.add("dam")
        elif number == 31 and has(r"\balpha\b") and not has(r"\b(?:beta|gamma)\b"):
            if has(r"\b(?:ground|summit|rock|soil|terrain|slope)\b.{0,40}"
                   r"\b(?:unstable|instability|give way|shift\w*|collaps\w*|unsound|unsteady)\b"
                   r"|\b(?:unstable|shifting)\s+(?:ground|summit|slope|soil)\b"
                   r"|\balpha(?: ridge)? (?:is|remains|has become|could be) (?:geologically )?unstable\b"
                   r"|\b(?:landslide|landslip)\b.{0,55}\b(?:unstable|collapse|give way)\b"):
                found.add("instability")
            if has(r"\b(?:gales?|too windy)\b"
                   r"|\b(?:severe|dangerous|strong|high|fierce|powerful|violent|damaging)\s+"
                   r"(?:wind\w*|gust\w*)\b|\b(?:wind\w*|gust\w*)\b.{0,45}"
                   r"\b(?:unsafe|destabili[sz]\w*|topple\w*|impossible|too strong|blow .+ over)\b"):
                found.add("wind")
        elif number == 5 and has(r"\bstevens\b") and not has(r"\b(?:roberts|jones)\b"):
            if _fundraising(clause):
                found.add("fundraising")
    return tuple(c for c in CLAIMS[number] if c in found)


def classify_text(case: Case | int, text: str, *,
                  annotations: Mapping[str, SpeechAnnotation | dict] | None = None) -> dict:
    """Classify a complete fact or utterance and describe the basis for its labels.

    Args:
        case: Pinned case or numeric source id.
        text: Full text supplied to a player.
        annotations: Optional reviewed labels keyed by exact, unmodified utterance.
            Each label may be a SpeechAnnotation or a JSON object with claims and bundled fields.

    Returns:
        Claim labels, match method and bundle status for this complete text.
        Unknown speech receives provisional suggestions even when no claim matches.
    """
    number = _case_id(case)
    known = _KNOWN[number].get(_normal(text))
    if annotations is not None and text in annotations:
        label = annotations[text]
        if isinstance(label, dict) and isinstance(label.get("claims"), (list, tuple)):
            label = SpeechAnnotation(tuple(label["claims"]), label.get("bundled"))
        if not isinstance(label, SpeechAnnotation) or (
            label.bundled is not None and type(label.bundled) is not bool
        ):
            raise ValueError("Expected reviewed speech labels and an optional boolean bundle flag")
        if not isinstance(label.claims, (tuple, list)) or not all(c in CLAIMS[number] for c in label.claims):
            raise ValueError("Reviewed speech contains a claim outside this case")
        claims = tuple(c for c in CLAIMS[number] if c in label.claims)
        bundle = ("confirmed" if label.bundled or len(claims) > 1 else
                  "possible" if label.bundled is None and not known else "none")
        return {"claims": claims, "method": "reviewed", "bundle_status": bundle}
    if known is not None:
        return {"claims": (known,), "method": "pinned_fact", "bundle_status": "none"}
    claims = _suggest(number, text)
    return {"claims": claims, "method": "unreviewed",
            "bundle_status": "confirmed" if len(claims) > 1 else "possible"}


def match_claims(case: Case | int, text: str, *,
                 annotations: Mapping[str, SpeechAnnotation | dict] | None = None) -> tuple[str, ...]:
    """Return focal claims affirmed by a known fact or suggested for free text.

    Args:
        case: Pinned case or source id 2, 31 or 5.
        text: Full fact or speech, without record ids.
        annotations: Optional exact-text review overriding automatic speech suggestions.

    Returns:
        A tuple drawn from river, dam, instability, wind and fundraising.
    """
    return classify_text(case, text, annotations=annotations)["claims"]
