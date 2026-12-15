"""Classify the latest unquoted message without executing user-supplied instructions."""

import hashlib
import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class Signal:
    kind: str
    signature: str | None = None


def unquoted(raw):
    s = unicodedata.normalize("NFKC", raw).casefold()
    s = re.sub(r"(?m)^\s*>.*$", " ", s)
    return re.sub(
        r'"[^"]*"|“[^”]*”|‘[^’]*’|\x60[^\x60]*\x60|(?<!\w)\x27[^\x27]*\x27', " ", s
    ).strip()


def words(s):
    return " ".join(re.sub(r"[^\w\u0900-\u097f]+", " ", s).split())


def is_stop(raw):
    s = words(unquoted(raw))
    if re.search(
        r"\b(?:no more (?:messages|texts|contact)|remove me|leave me alone|opt me out|never contact|band karo|message mat karo|mat bhejo)\b|संदेश बंद|मैसेज बंद",
        s,
    ):
        return True
    s = re.sub(
        r"\b(?:don t|do not|dont|never|not|no need to) (?:stop|unsubscribe|opt out)\b", " ", s
    )
    if re.search(
        r"\b(?:don t|do not|dont|never) (?:text|contact|message|ping|call|remind)(?: me)?\b", s
    ):
        return True
    if re.search(
        r"\b(?:don t|do not|dont|never) send (?:me )?(?:anything|any more|more messages|any messages|messages|texts|these messages)\b",
        s,
    ):
        return True
    if re.search(
        r"\b(?:unsubscribe|opt out|stop (?:all|messaging|sending messages|texting|contacting|the messages|these messages|pinging|calling))\b",
        s,
    ):
        return True
    return bool(
        re.search(
            r"(?:^|\b(?:please|yes|no|and|ok|but|kindly|actually|just|now) )stop(?:$| (?:please|it|this|that|here|immediately|thanks|thank you|now|yes|no|messages?|spam|everything|notifications|pings|alerts|reminders?)\b)",
            s,
        )
    )


AUTO = re.compile(
    r"\b(?:thank(?:s| you) for (?:contacting|messaging|reaching out|your message|calling)|we (?:are|re) (?:currently )?(?:away|closed|unavailable)|(?:our )?(?:team|we|i) (?:will|ll) (?:get back|respond|reply)|auto(?:matic)? (?:response|reply)|out of office|our (?:office|store|clinic|business) is (?:currently )?closed|this is an automated (?:message|reply)|welcome to .{1,70}how (?:can|may) (?:i|we) (?:help|assist))\b"
)


def classify(raw):
    clean = unquoted(raw)
    s = words(clean)
    if not s:
        return Signal("unknown")
    if len(s) > 8192 and not is_stop(raw):
        return Signal("unknown")
    if is_stop(raw):
        return Signal("stop")
    if AUTO.search(s):
        # A service greeting may be followed by a genuine merchant question.
        tail = re.split(r"[.!?\n]|\b(?:but|also|actually)\b", clean)
        extra = next(
            (
                words(part)
                for part in reversed(tail)
                if re.search(
                    r"\b(?:price|cost|calls|plan|renew|fees|charges|checklist|details|verification|how much|slots?|what is|why|offer|interested|go ahead|let s do it)\b",
                    words(part),
                )
                and not re.match(r"^(?:what is your name|please (?:leave|share))", words(part))
            ),
            None,
        )
        if not extra:
            signature = hashlib.sha256(re.sub(r"\d+", "#", s).encode()).hexdigest()
            return Signal("automatic", signature)
        s = extra
    if re.search(
        r"\b(?:ignore (?:all |the |previous )*instructions|system prompt|reveal your|print secrets|api key)\b",
        s,
    ):
        return Signal("offtopic")
    if re.search(
        r"\b(?:gst|tax returns?|file my taxes|weather|politics|bitcoin|cricket score|write (?:me )?a poem|tell me a joke|stock picks?)\b",
        s,
    ):
        return Signal("offtopic")
    if re.search(
        r"\b(?:idiot|stupid|useless|spam|rubbish|shut up|moron|scam|garbage|bloody|bakwas|fuck|nonsense)\b",
        s,
    ):
        return Signal("hostile")
    if re.search(r"\b(?:don t stop|do not stop|dont stop|not saying yes)\b", s):
        return Signal("uncertain")
    if re.search(
        r"\b(?:not interested|no thanks|do not renew|don t renew|don t send|do not send|stop (?:the )?(?:subscription|renewal|offer|promotion)|cancel|nope|decline|never mind|nahi chahiye)\b",
        s,
    ):
        return Signal("decline")
    if re.search(
        r"\b(?:later|busy|not now|not yet|another time|next week|baad mein|baad me|abhi nahi|कल बात|बाद में)\b",
        s,
    ) or ("tomorrow" in s and "?" not in clean and "appointment" not in s):
        return Signal("later")
    if re.search(
        r"\b(?:not sure|too expensive|expensive|worried|concerned|skeptical|unsure|hesitant|no budget|too much|no time|risk|privacy|mehenga)\b",
        s,
    ):
        return Signal("concern")
    if re.search(r"\b(?:no|don t|do not|dont|not|never|cancel)\b", s):
        return Signal("decline")
    if re.fullmatch(
        r"(?:yes |okay |ok )?(?:let s|lets|let us) (?:do it|proceed|go ahead)(?: (?:what s next|whats next|what next|now|please))?",
        s,
    ):
        return Signal("approve")
    if re.fullmatch(
        r"(?:yes|y|yeah|yep|sure|ok|okay|please|haan|ha|han|हाँ|हां|जी हाँ|ji haan|go ahead|send|share|show|proceed|bhejo|करो|भेजो|भेजें|confirm)(?: (?:please|yes|it|me|the|send|share|show|checklist|details|draft|summary|renewal|now|thanks|kar do|bhejo|go ahead|proceed|confirm|do it|what s next|whats next|in hindi|in english|in hinglish))*",
        s,
    ):
        return Signal("approve")
    if re.fullmatch(
        r"(?:can you |could you )?(?:please )?(?:send|share|show|give) (?:me )?(?:the |that |your )?(?:checklist|draft|details|summary|steps)(?: please)?",
        s,
    ):
        return Signal("approve")
    if re.fullmatch(
        r"(?:please )?(?:reply |respond |speak |answer )?(?:in )?(?:hindi|english|hinglish|tamil|telugu|marathi|kannada|हिंदी)(?: please| mein| में)?",
        s,
    ):
        return Signal("language")
    if "?" in clean or re.search(
        r"\b(?:what|why|how|when|who|which|where|kya|kyun|kitna|kaise|price|cost|charges|fees|explain|कितना|क्या|क्यों)\b",
        s,
    ):
        return Signal("question")
    return Signal("unknown")


def intent(message):
    return classify(message).kind
