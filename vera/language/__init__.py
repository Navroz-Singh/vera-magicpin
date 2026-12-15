"""Choose language from the current recipient only. Never infer it from a name."""

import re

from vera.dialogue.intents import unquoted
from vera.resolve.facts import items, obj

ALIASES = {
    "english": "en",
    "hindi": "hi",
    "हिंदी": "hi",
    "हिन्दी": "hi",
    "hinglish": "hi-en",
    "tamil": "ta-en",
    "telugu": "te-en",
    "kannada": "kn-en",
    "marathi": "mr-en",
}
SUPPORTED = frozenset(ALIASES.values())


def code(raw):
    value = str(raw).strip().casefold().replace("_", "-").removesuffix(" mix")
    if value in ("mr", "ta", "te", "kn"):
        return value + "-en"
    return ALIASES.get(value, value if value in SUPPORTED else None)


def preference(text):
    raw = unquoted(text)
    # Names of languages in unrelated messages do not establish a preference.
    names = "|".join(ALIASES)
    matches = re.findall(
        rf"(?:^|\b(?:in|use|prefer|switch to|speak|reply|answer|please)\s+)({names})(?=\b|$)", raw
    )
    for match in reversed(matches):
        if re.search(rf"(?:not|no|avoid|don't use) (?:in )?{match}\b", raw):
            continue
        if raw.startswith(match) and not re.match(
            rf"{match}(?:$|[.!?,]|\s+(?:please|mein|me|only|में|mai|में ही))", raw
        ):
            continue
        return code(match)
    return None


def meaningful(text):
    raw = unquoted(text)
    if len(raw.split()) < 2:
        return None
    for start, end, lang in [
        (0x0B80, 0x0BFF, "ta-en"),
        (0x0C00, 0x0C7F, "te-en"),
        (0x0C80, 0x0CFF, "kn-en"),
        (0x0900, 0x097F, "hi"),
    ]:
        if sum(start <= ord(ch) <= end for ch in raw) >= 3:
            return lang
    if re.search(r"\b(kya|kaise|kitna|kitne|nahi|batao|bhejo|haan|karna|theek|chahiye)\b", raw):
        return "hi-en"
    if re.search(r"\b(how|why|what|could|would|please|when|does|where)\b", raw):
        return "en"
    return None


def profile(data):
    identity = obj(data.get("identity"))
    return (
        code(identity.get("language_pref"))
        or code(obj(data.get("preferences")).get("language"))
        or next((code(v) for v in items(identity.get("languages")) if code(v)), None)
        or "en"
    )


def selected(data, contact=None, text=""):
    return (
        preference(text)
        or getattr(contact, "explicit_language", None)
        or meaningful(text)
        or getattr(contact, "recent_language", None)
        or profile(data)
    )


def choose_plan(plan, context, contact=None):
    record = context.customer or context.merchant
    data = record.payload.unpack()
    lang = selected(data, contact)
    if not contact or not (contact.explicit_language or contact.recent_language):
        # Use only past inbound rows, ignoring automated or quoted material.
        from vera.resolve.facts import instant

        history = []
        for row in items(data.get("conversation_history")):
            if (
                obj(row).get("from") != ("customer" if context.customer else "merchant")
                or row.get("automatic")
                or row.get("engagement") in ("auto_reply", "automatic", "canned")
            ):
                continue
            try:
                at = instant(row["ts"])
            except (ValueError, KeyError, TypeError):
                continue
            if at <= context.event_time and isinstance(row.get("body"), str):
                history.append((at, row["body"]))
        ordered = sorted(history, reverse=True)
        lang = next(
            (v for fn in (preference, meaningful) for _, body in ordered if (v := fn(body))), lang
        )
    return plan.model_copy(update={"language": lang})
