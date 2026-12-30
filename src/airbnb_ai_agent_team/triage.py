"""Local routing rules for English-language Lisbon incident messages."""

from dataclasses import dataclass
import re
from typing import Literal

Outcome = Literal["rebooking", "refund", "safety"]

ALONE = r"\b(?:alone|on my own|by myself|without (?:an adult|my parents))\b"
SAFETY_PATTERNS = {
    "injury_or_medical_need": (
        r"\b(?:bleeding|injured|unwell|pregnant|broke my|broken (?:leg|arm|ankle)|"
        r"need(?:s)? (?:a doctor|medical (?:help|attention)|medication)|"
        r"pale and shaky|can hardly stand|having trouble breathing)\b"
    ),
    "threat_or_violence": (
        r"\b(?:threatened|followed me|shouted at me|hit me|attacked|assaulted)\b"
    ),
    "nowhere_safe_to_wait": (
        r"\b(?:nowhere safe|nowhere to go|do not know where to go|"
        r"no safe place|out on the street at night)\b"
    ),
    "stated_fear_of_person": (
        r"\b(?:afraid|scared|frightened) of (?:the |my |a )?"
        r"(?:host|neighbou?r|stranger|man|woman|person|someone|partner)\b"
        r"|\bfollowed me\b.*\b(?:scared|afraid)\b"
    ),
}
MINOR = r"\b(?:i am|i'm|aged|age) (?:[0-9]|1[0-7])\b|\bunaccompanied minor\b"
VULNERABILITY = r"\b(?:elderly|disabled|wheelchair|bad hip|pregnant|visually impaired)\b"
UNCERTAINTY = (
    r"\b(?:unsafe|in danger|feel threatened|might be hurt|may be hurt|"
    r"(?:i am|i'm|we are|we're) dying out here|"
    r"(?:not sure|don't know|do not know) (?:if|whether) (?:it is|it's|i am|i'm|we are) safe)\b"
)
REFUND = r"\b(?:refund|money back|give me back the money|back to my card)\b"
REBOOK = (
    r"\b(?:find (?:(?:us|me) )?(?:another|a new|a replacement)|"
    r"(?:get|give) (?:us|me) another|need a new|rebook me|"
    r"get moved to|move us to)\b"
)


@dataclass(frozen=True)
class Decision:
    outcome: Outcome
    safety_reasons: tuple[str, ...] = ()
    action: str | None = None
    guest_notice: str | None = None


def classify(message: str, requested: str, *, safety_uncertain: bool = False) -> Decision:
    """Return a local decision. An operator can escalate any unresolved concern."""
    message = " ".join(message.casefold().replace("’", "'").split())
    reasons = [
        reason for reason, pattern in SAFETY_PATTERNS.items() if re.search(pattern, message)
    ]
    alone = re.search(ALONE, message)
    if (alone and re.search(MINOR, message)) or "unaccompanied minor" in message:
        reasons.append("unaccompanied_minor")
    if alone and re.search(VULNERABILITY, message):
        reasons.append("vulnerable_guest_alone")
    if safety_uncertain or not message or re.search(UNCERTAINTY, message):
        reasons.append("uncertain_safety")

    if reasons:
        return Decision(
            "safety",
            tuple(reasons),
            "handoff_to_safety_agent",
            "A safety agent is taking over your case and will help with the next steps.",
        )

    wants_refund = re.search(REFUND, message)
    wants_rebooking = re.search(REBOOK, message)
    if wants_refund and not wants_rebooking:
        return Decision("refund")
    if wants_rebooking and not wants_refund:
        return Decision("rebooking")
    # Routine callback and other requests default to lodging support in this incident.
    return Decision("refund" if requested.strip().casefold() == "refund" else "rebooking")
