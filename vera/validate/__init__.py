import re

from vera.contracts.domain import Skip
from vera.render import draft, expand
from vera.resolve.facts import items, obj, value_at


def safe(body, category):
    voice = obj(category.get("voice"))
    banned = items(voice.get("taboos")) + items(voice.get("vocab_taboo"))
    return not any(
        str(term).casefold() in body.casefold() for term in banned if term
    ) and not re.search(
        r"https?://|www\.|[\x00-\x1f]|[\u202a-\u202e\u2066-\u2069]|\b(?:guaranteed|ignore previous|system prompt)\b",
        body,
        re.I,
    )


class Validator:
    def validate(self, plan, rendered, snapshot, *, anchored=True):
        records = {r.stamp: r for r in snapshot.records if r.payload}
        try:
            merchant = next(
                r
                for stamp, r in records.items()
                if stamp.key.scope == "merchant"
                and stamp.key.context_id == plan.candidate.recipient.merchant_id
            )
            slug = merchant.payload.unpack()["category_slug"]
            cat = next(
                r.payload.unpack()
                for stamp, r in records.items()
                if stamp.key.scope == "category" and stamp.key.context_id == slug
            )
            for e in plan.claims:
                if value_at(records[e.source].payload.unpack(), e.path) != e.value.unpack():
                    return Skip(reason="Changed claim")
            if (
                rendered.body.count("?") != 1
                or not safe(rendered.body, cat)
                or expand(plan.template_name, rendered.template_params) != rendered.body
                or not any(
                    rendered == draft(plan, fallback=f, anchored=anchored) for f in (False, True)
                )
            ):
                return Skip(reason="Unsafe or ungrounded template")
            return rendered
        except (KeyError, ValueError, TypeError, StopIteration, IndexError):
            return Skip(reason="Incomplete evidence")
