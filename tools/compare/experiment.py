"""Standalone multinomial Naive Bayes trial. The live application never imports this module."""

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict

from vera.content.variants import APPROVED
from vera.dialogue.intents import intent
from vera.language.wording import line

TRAIN = {
    "approve": [
        "yes please send it",
        "lets go ahead",
        "okay do it",
        "send the details",
        "sure proceed",
    ],
    "stop": [
        "stop messaging me",
        "remove me now",
        "unsubscribe",
        "do not contact me",
        "opt me out",
    ],
    "decline": ["no thanks", "not interested in that", "don't renew this", "not this offer"],
    "later": ["busy now", "another time", "ask later", "remind me tomorrow"],
    "question": ["how much", "what is the price", "when is it", "why did calls drop"],
    "concern": ["I am worried", "this is expensive", "risk concerns", "not sure about that"],
}
PROBES = [
    ("yes but stop messaging me", "stop"),
    ("never contact me again", "stop"),
    ("Ok lets do it. Whats next?", "approve"),
    ("yes please send me the checklist", "approve"),
    ("how much does it cost", "question"),
    ("why did this happen", "question"),
    ("I am not sure", "concern"),
    ("too expensive", "concern"),
    ("not now", "later"),
    ("please ask later", "later"),
    ("no thanks to this offer", "decline"),
    ("don't renew", "decline"),
    ("please unsubscribe me", "stop"),
    ("go ahead please", "approve"),
    ("yes, remove me", "stop"),
    ("do not send it", "decline"),
]


def tokens(s):
    return re.findall(r"\w+", s.casefold())


@dataclass
class Classifier:
    examples: dict

    def __post_init__(self):
        self.counts = {
            k: Counter(word for text in rows for word in tokens(text))
            for k, rows in self.examples.items()
        }
        self.vocab = {word for counter in self.counts.values() for word in counter}

    def predict(self, text):
        def score(k):
            c = self.counts[k]
            return math.log(len(self.examples[k])) + sum(
                math.log((c[token] + 1) / (c.total() + len(self.vocab)))
                for token in tokens(text)
                if token in self.vocab
            )

        return max(sorted(self.counts), key=score)


class Proposal(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    kind: Literal["approve", "stop", "decline", "later", "question", "concern"]
    language: str
    wording: str


def guarded(raw, kind, key, lang, baseline):
    """The caller fixes the intent and locale. No suggestions can select an action."""
    try:
        proposed = Proposal.model_validate_json(raw)
        if proposed.kind != kind or proposed.language != lang:
            return baseline
        return line(key, lang, baseline, catalog={(key, lang): proposed.wording})
    except (ValueError, TypeError):
        return baseline


def offline(provider, kind, key, lang, baseline):
    try:
        return guarded(provider(), kind, key, lang, baseline)
    except (TimeoutError, ConnectionError, PermissionError):
        return baseline


def trial():
    model = Classifier(TRAIN)
    rules = sum(intent(s) == expected for s, expected in PROBES)
    correct = sum(model.predict(s) == expected for s, expected in PROBES)
    missed = sum(expected == "stop" and model.predict(s) != "stop" for s, expected in PROBES)
    picker = Classifier(
        {
            "check": ["profile check steps", "checklist for listing"],
            "renew": ["review my plan", "renewal review details"],
            "help": ["plan my visit", "another visit"],
        }
    )
    variants = [
        ("show me the verification checklist", "check", "hi"),
        ("help with my plan", "renew", "hi-en"),
        ("another visit please", "help", "ta-en"),
        ("please check my renewal", "renew", "te-en"),
        ("review the listing", "check", "mr-en"),
        ("help me plan a visit", "help", "kn-en"),
    ]
    accepted = 0
    for prompt, key, lang in variants:
        selected = picker.predict(prompt)
        baseline = APPROVED[key, "en"]
        payload = json.dumps(
            dict(kind=model.predict("yes please"), language=lang, wording=APPROVED[selected, lang])
        )
        accepted += guarded(payload, "approve", key, lang, baseline) == APPROVED[key, lang]
    return dict(
        probes=len(PROBES),
        rules_correct=rules,
        naive_bayes_correct=correct,
        missed_stops=missed,
        variant_probes=len(variants),
        accepted_variants=accepted,
    )


if __name__ == "__main__":
    print(json.dumps(trial(), indent=2))
