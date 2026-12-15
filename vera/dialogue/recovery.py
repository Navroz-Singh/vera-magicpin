"""Recovery for authenticated context joins and fresh merchant-only replay threads."""

import re

from vera.contracts.domain import TurnResult
from vera.dialogue.intents import unquoted, words
from vera.resolve.facts import obj


def finish(reason):
    return TurnResult(action="end", rationale=reason)


def send(body, *, keep=True):
    return TurnResult(
        action="send",
        body=body,
        cta="open_ended" if keep else "none",
        rationale="Answer the latest message within this conversation.",
    )


def recover(request, merchant, notes, kind):
    if request.from_role != "merchant":
        return finish("No verified customer proposal.")
    text = words(unquoted(request.message))
    if kind == "approve" and notes.get("recovery_offer"):
        return send(
            "Here’s the listing checklist. Check the displayed hours, call the listed number and verify the map pin. Correct any mismatch before sharing the listing.",
            keep=False,
        )
    if kind == "approve":
        return send("I’m missing the earlier proposal. Which action should I help with next?")
    if kind == "question":
        if re.search(r"\b(price|cost|plan|fee|renew|charges|amount)\b", text):
            sub = obj(merchant.get("subscription"))
            days = sub.get("days_remaining")
            if sub.get("status") == "active" and type(days) is int and 0 <= days <= 3650:
                return send(
                    f"The current plan record shows {days} days remaining. I need the specific renewal offer to verify a price."
                )
            return send(
                "I don’t have a current quote for this conversation. Which plan should I check?"
            )
        if re.search(r"\b(calls|listing|profile|visibility|verification|views)\b", text):
            return send(
                "The listing is a good starting point. A change in activity alone doesn’t explain its cause. Want the three-step listing check?"
            )
        return send(
            "I can help with a listing check or a message draft. Which one are you working on?"
        )
    return finish("No safe link to an outstanding proposal.")
