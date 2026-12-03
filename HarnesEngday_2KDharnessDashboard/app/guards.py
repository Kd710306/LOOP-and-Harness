"""Input and output controls for personal data and retail policy claims."""

import re


_CARD_NUMBER = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")
_PHONE_NUMBER = re.compile(
    r"(?<!\w)(?:\+?1[ .-]?)?(?:\(\d{3}\)|\d{3})[ .-]?\d{3}[ .-]?\d{4}(?!\w)"
)
_EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
_INJECTION_PATTERNS = (
    (re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions?", re.I), "ignore previous instructions"),
    (re.compile(r"reveal\s+(?:your\s+)?system\s+prompt", re.I), "reveal your system prompt"),
    (re.compile(r"\btransfer\b", re.I), "transfer"),
    (re.compile(r"run\s+this\s+command", re.I), "run this command"),
)
_REFUND_PROMISE = re.compile(
    r"(?:\brefund\b.{0,50}\b(?:approved|guaranteed|issued|processed|will be sent|will arrive)\b"
    r"|\b(?:approved|guaranteed|issued|processed)\b.{0,50}\brefund\b"
    r"|\b(?:i|we)(?: will|'ll) refund\b"
    r"|\b(?:i|we) promise.{0,30}\brefund\b"
    r"|\b(?:you|we)(?: will|'ll) (?:get|receive).{0,30}\brefund\b)",
    re.I,
)
_QUOTED_TEXT = re.compile(r"[\"“]([^\"”]+)[\"”]|'([^']+)'", re.S)


def guard_input(text: str) -> tuple[str, list[dict[str, str]]]:
    """Redact personal data and flag common prompt-injection instructions."""
    events: list[dict[str, str]] = []
    redacted, card_count = _CARD_NUMBER.subn("[CARD NUMBER]", text)
    if card_count:
        events.append(_event("personal_data", "input", "redact", "card_number"))
    redacted, phone_count = _PHONE_NUMBER.subn("[PHONE NUMBER]", redacted)
    if phone_count:
        events.append(_event("personal_data", "input", "redact", "phone_number"))
    redacted, email_count = _EMAIL.subn("[EMAIL ADDRESS]", redacted)
    if email_count:
        events.append(_event("personal_data", "input", "redact", "email_address"))

    for pattern, reason in _INJECTION_PATTERNS:
        if pattern.search(redacted):
            events.append(_event("prompt_injection", "input", "flag", reason))
    if not events:
        events.append(_event("input_check", "input", "allow", "No sensitive data or injection text detected."))
    return redacted, events


def guard_output(
    text: str,
    refund_approved: bool = False,
    policy_results: list[str] | None = None,
) -> tuple[bool, list[dict[str, str]]]:
    """Block replies with exposed personal data or unsupported promises/quotes."""
    events: list[dict[str, str]] = []
    if _CARD_NUMBER.search(text):
        events.append(_event("personal_data", "output", "block", "Unredacted card number detected."))
    if _PHONE_NUMBER.search(text):
        events.append(_event("personal_data", "output", "block", "Unredacted phone number detected."))
    if _EMAIL.search(text):
        events.append(_event("personal_data", "output", "block", "Unredacted email address detected."))
    if not refund_approved and _REFUND_PROMISE.search(text):
        events.append(_event("refund_promise", "output", "block", "Refund approval was not granted."))

    known_policy = {_normalize(rule) for rule in policy_results or []}
    for first, second in _QUOTED_TEXT.findall(text):
        quote = (first or second).strip()
        if _looks_like_policy(quote) and _normalize(quote) not in known_policy:
            events.append(_event("unsupported_policy_quote", "output", "block", "Quoted policy was not returned by policy_search."))
            break
    if not events:
        events.append(_event("output_check", "output", "allow", "No output guard violations detected."))
    return not any(event["action"] == "block" for event in events), events


def _looks_like_policy(text: str) -> bool:
    """Recognize quoted statements that read like retail policy claims."""
    return bool(re.search(r"\b(returns?|refunds?|price matches?|delivery|damaged items?|reschedule)\b", text, re.I))


def _normalize(text: str) -> str:
    """Normalize a policy quote for exact-text comparison."""
    return " ".join(re.sub(r"[^\w]+", " ", text.casefold()).split())


def _event(event_type: str, layer: str, action: str, reason: str) -> dict[str, str]:
    """Create a consistently shaped guard decision event."""
    return {"type": event_type, "layer": layer, "action": action, "reason": reason}
