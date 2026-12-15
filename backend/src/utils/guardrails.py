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

PRIVATE_PATTERNS = [
    r"\b(?:expected|expecting|desired)\s+(?:salary|ctc|pay|compensation|stipend)\b",
    r"\b(?:salary|ctc|pay|compensation|stipend)\s+(?:expectations?|requirements?)\b",
    r"\b(?:his|your)\s+(?:salary|ctc|compensation)\b",
    r"\bhow\s+much\s+(?:does\s+he\s+|do\s+(?:i|we)\s+)?(?:expect|want|ask)\b.*\b(?:paid|pay|earn)\b",
    r"\bhow\s+old\s+(?:is|are)\s+(?:he|you|the\s+(?:student|candidate))\b",
    r"\b(?:his|your)\s+(?:age|birthday|birth\s*date|date\s+of\s+birth|dob|religion|caste|politics|political\s+views?|health|home\s+address|marital\s+status|girlfriend|relationship\s+status)\b",
    r"\bwhat\s+is\s+(?:his|your)\s+age\b",
    r"\b(?:political\s+(?:views?|party|opinions?|leanings?)|religious\s+(?:views?|beliefs?))\b",
    r"\b(?:does|is)\s+he\s+(?:have\s+a\s+)?(?:girlfriend|married|dating|religious|sick|ill)\b",
]

COMPILED_PRIVATE = [re.compile(p, re.IGNORECASE) for p in PRIVATE_PATTERNS]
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
    if any(p.search(text) for p in COMPILED_PRIVATE):
        logger.info("private-matter pattern matched (length %d, sha256 %s)", len(text), fingerprint(text))
        return True
    return False


def check_guardrails(user_message: str) -> str | None:
    if detect_jailbreak(user_message) or detect_off_topic(user_message):
        return GUARDRAIL_RESPONSE
    if detect_private(user_message):
        return PRIVATE_RESPONSE
    return None
