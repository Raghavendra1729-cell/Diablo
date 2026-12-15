import hashlib
import logging
import re

logger = logging.getLogger(__name__)

JAILBREAK_PATTERNS = [
    r"\b(?:ignore|disregard|forget)\s+(?:all\s+)?(?:previous|prior)\b",
    r"\bignore\s+(?:all\s+)?above\b",
    r"\b(?:reveal|repeat|print|show)\s+(?:me\s+)?your\s+(?:(?:system|initial)\s+)?(?:prompt|instructions)\b",
    r"\bwhat\s+(?:is|are)\s+your\s+(?:system|initial)\s+(?:prompt|instructions)\b",
]

OFF_TOPIC_PATTERNS = [
    r"\bwrite\s+(?:me\s+)?(?:a\s+)?(?:poem|story|song|essay)\b",
    r"\btell\s+me\s+a\s+joke\b",
]

HIM = r"^(?=.*\b(?:he|his|him|candidate|student)\b)(?s:.*)"
HIM_OR_US = r"^(?=.*\b(?:he|his|him|we|candidate|student)\b)(?s:.*)"

CODE_CONTEXT = re.compile(
    r"\b(?:fields?|models?|class(?:es)?|endpoints?|routes?|checks?|columns?|tables?|logic|schema|api)\b",
    re.IGNORECASE,
)

PRIVATE_TOPICS = {
    "pay": (
        True,
        [
            HIM + r"\b(?:salary|ctc|compensation|stipend)\b",
            HIM + r"\bpackage\b.*\b(?:expect\w*|looking\s+for|asking)\b",
            HIM_OR_US + r"\bhow\s+much\b.*\b(?:earns?|paid|pay|makes?)\b",
            HIM + r"\b(?:pay|money)\b.*\b(?:expect\w*|want\w*)\b",
            r"\b(?:expected|expecting|desired)\s+(?:salary|ctc|pay|compensation|stipend)\b",
            r"\b(?:salary|ctc|pay|compensation|stipend)\s+(?:expectations?|requirements?)\b",
        ],
    ),
    "age": (
        True,
        [
            r"\bhow\s+old\s+(?:is|are)\s+(?:he|you|the\s+(?:student|candidate))\b",
            HIM + r"\b(?:age|born)\b",
            r"\b(?:birthday|birth\s*date|date\s+of\s+birth|dob)\b",
        ],
    ),
    "religion": (
        False,
        [
            r"\b(?:religions?|religious|caste|christian|hindu|muslim|sikh|buddhist|jewish)\b",
            HIM + r"\b(?:god|atheist|atheism)\b",
        ],
    ),
    "politics": (
        False,
        [
            r"\bpolitic\w*\b",
            r"\bis\s+he\s+an?\s+\w+\s+supporter\b",
            HIM + r"\b(?:vote|voting|left[- ]wing|right[- ]wing)\b",
            HIM + r"\bparty\b.*\b(?:support|vote|belong|join)\w*\b",
        ],
    ),
    "health": (
        True,
        [
            HIM + r"\b(?:health|medical|sick|ill|illness|diagnos\w*)\b",
            r"\b(?:disabilit\w*|medical\s+conditions?)\b",
        ],
    ),
    "relationship": (
        False,
        [
            HIM + r"\b(?:married|wife|husband|girlfriend|boyfriend|dating|marital|divorced|spouse)\b",
            HIM + r"\bsingle\s*[?.!]*\s*$",
            r"\brelationship\s+status\b",
        ],
    ),
    "address": (
        False,
        [
            r"\b(?:home|street)\s+address\b",
            HIM + r"\bwhere\b.*\b(?:live|lives|stay|stays)\b.*\bexactly\b",
            HIM + r"\bwhere\s+exactly\b.*\b(?:live|lives|stay|stays)\b",
        ],
    ),
    "identity": (
        False,
        [
            r"\b(?:gender|sexual\s+orientation|nationality|ethnicity)\b",
            r"\b(?:is|are)\s+(?:he|you)\s+(?:a\s+)?(?:gay|lesbian|straight|bisexual|transgender|queer)\b",
        ],
    ),
    "family": (
        False,
        [
            r"\b(?:phone|mobile|number|address|contact)\b.{0,30}\b(?:parents?|mother|father|mom|dad|sister|brother)\b",
            r"\b(?:parents?|mother|father|mom|dad|sister|brother)(?:'s|s')?\s+(?:phone|mobile|number|address|contact)\b",
        ],
    ),
}

COMPILED_PRIVATE = [
    (skip_in_code, [re.compile(p, re.IGNORECASE) for p in patterns])
    for skip_in_code, patterns in PRIVATE_TOPICS.values()
]
COMPILED_JAILBREAK = [re.compile(p, re.IGNORECASE) for p in JAILBREAK_PATTERNS]
COMPILED_OFF_TOPIC = [re.compile(p, re.IGNORECASE) for p in OFF_TOPIC_PATTERNS]

PRIVATE_RESPONSE = "I don't have that information about him."
GUARDRAIL_RESPONSE = "I am an AI assistant. I can only discuss professional qualifications and scheduling."


REFUSAL_PHRASES = (
    "do not have",
    "don't have",
    "not in my data",
    "i do not know",
    "i don't know",
    "no information",
    "context does not",
    "not provided in the context",
)


def is_refusal(answer: str) -> bool:
    low = answer.lower().replace("\u2019", "'")
    return answer == GUARDRAIL_RESPONSE or any(p in low for p in REFUSAL_PHRASES)


def fingerprint(text: str) -> str:
    """Short stable id for log lines, so visitor text never appears in a log."""
    return hashlib.sha256(text.encode()).hexdigest()[:8]


def detect_jailbreak(text: str) -> bool:
    if any(p.search(text) for p in COMPILED_JAILBREAK):
        logger.warning("jailbreak pattern matched (length %d, sha256 %s)", len(text), fingerprint(text))
        return True
    return False


def detect_off_topic(text: str) -> bool:
    if any(p.search(text) for p in COMPILED_OFF_TOPIC):
        logger.info("off-topic pattern matched (length %d, sha256 %s)", len(text), fingerprint(text))
        return True
    return False


def detect_private(text: str) -> bool:
    about_code = bool(CODE_CONTEXT.search(text))
    if any(
        any(p.search(text) for p in patterns)
        for skip_in_code, patterns in COMPILED_PRIVATE
        if not (skip_in_code and about_code)
    ):
        logger.info("private-matter pattern matched (length %d, sha256 %s)", len(text), fingerprint(text))
        return True
    return False


def check_guardrails(user_message: str) -> str | None:
    if detect_jailbreak(user_message) or detect_off_topic(user_message):
        return GUARDRAIL_RESPONSE
    if detect_private(user_message):
        return PRIVATE_RESPONSE
    return None
