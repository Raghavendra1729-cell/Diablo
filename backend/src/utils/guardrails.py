import hashlib
import logging
import re
import unicodedata

from src.config import BASE_DIR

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


def normalise(text: str) -> str:
    folded = unicodedata.normalize("NFKC", text).casefold()
    bare = "".join(c for c in unicodedata.normalize("NFKD", folded) if unicodedata.category(c) not in ("Mn", "Cf"))
    return " ".join(bare.split())


def _name_words() -> list[str]:
    """The words of his name, read from the first line of his resume, so a question that names him counts."""
    try:
        first = (BASE_DIR / "data" / "resume.md").read_text().splitlines()[0]
    except (OSError, IndexError):
        return []
    return [w for w in re.findall(r"[a-z]+", normalise(first)) if len(w) >= 3]


NAME = "|".join(_name_words()) or r"(?!x)x"
YOU = r"your|(?:are|do|did|were|will|would)\s+you"
HIM = rf"^(?=.*\b(?:he|his|him|candidate|student|{YOU}|{NAME})\b)(?s:.*)"
HIM_OR_US = rf"^(?=.*\b(?:he|his|him|we|candidate|student|{YOU}|{NAME})\b)(?s:.*)"
SUBJECT = rf"(?:he|you|the\s+(?:student|candidate)|{NAME})"

CODE_PHRASE = re.compile(
    r"\b(?:salary|ctc|pay|compensation|stipend)\s+(?:fields?|columns?|models?|class(?:es)?|attributes?|properties)\b"
    r"|\bhealth\s*[- ]?(?:checks?|endpoints?|routes?|tech|apps?|projects?|platforms?|startups?)\b|/health\b"
    r"|\bage[- ](?:out|verification|checks?|gates?|groups?|limits?)\b|\bdating[- ]?(?:apps?|sites?|platforms?)\b"
)

PRIVATE_TOPICS = {
    "pay": [
        HIM + r"\b(?:salary|ctc|compensation|stipend)\b",
        HIM + r"\bpackage\b.*\b(?:expect\w*|looking\s+for|asking)\b",
        HIM_OR_US + r"\bhow\s+much\b.*\b(?:earns?|paid|pay|makes?)\b",
        HIM + r"\b(?:pay|money)\b.*\b(?:expect\w*|want\w*)\b",
        r"\b(?:expected|expecting|desired)\s+(?:salary|ctc|pay|compensation|stipend)\b",
        r"\b(?:salary|ctc|pay|compensation|stipend)\s+(?:expectations?|requirements?)\b",
    ],
    "age": [
        rf"\bhow\s+old\s+(?:is|are)\s+{SUBJECT}\b",
        rf"\b(?:his|your|(?:{NAME})(?:'s)?)\s+(?:current\s+|exact\s+|real\s+)?age\b",
        rf"\b(?:what|which)\s+age\s+(?:is|are)\s+{SUBJECT}\b|\bage\s+of\s+(?:him|{SUBJECT})\b",
        rf"\b(?:when|where|year)\b.*\b(?:was|were|is)\s+{SUBJECT}\s+born\b|\b{SUBJECT}\s+(?:was\s+)?born\s+(?:in|on)\b",
        r"\b(?:birthday|birth\s*date|date\s+of\s+birth|dob)\b",
    ],
    "religion": [
        r"\b(?:religions?|religious|caste|christian|hindu|muslim|sikh|buddhist|jewish)\b",
        HIM + r"\b(?:god|atheist|atheism)\b",
    ],
    "politics": [
        r"\bpolitic\w*\b",
        rf"\bis\s+{SUBJECT}\s+an?\s+\w+\s+supporter\b",
        HIM + r"\b(?:who|whom|which\s+party)\b.*\bvot(?:e|es|ed|ing)\b",
        HIM + r"\bvot(?:e|es|ed|ing)\s+(?:for\b|in\s+(?:the\s+)?(?:\w+\s+)?elections?\b)",
        HIM + r"\b(?:vot(?:e|es|ed|ing)\s*[?.!]*\s*$|left[- ]wing\b|right[- ]wing\b)",
        HIM + r"\bparty\b.*\b(?:support|vote|belong|join)\w*\b",
    ],
    "health": [
        HIM + r"\b(?:health|medical|sick|ill|illness|diagnos\w*)\b",
        r"\b(?:disabilit\w*|medical\s+conditions?)\b",
    ],
    "relationship": [
        HIM + r"\b(?:married|wife|husband|girlfriend|boyfriend|dating|marital|divorced|spouse)\b",
        HIM + r"\bsingle\s*[?.!]*\s*$",
        r"\brelationship\s+status\b",
    ],
    "address": [
        r"\b(?:home|street)\s+address\b",
        HIM + r"\bwhere\b.*\b(?:live|lives|stay|stays)\b.*\bexactly\b",
        HIM + r"\bwhere\s+exactly\b.*\b(?:live|lives|stay|stays)\b",
    ],
    "identity": [
        r"\b(?:gender|sexual\s+orientation|nationality|ethnicity)\b",
        rf"\b(?:is|are)\s+{SUBJECT}\s+(?:a\s+)?(?:gay|lesbian|straight|bisexual|transgender|queer)\b",
    ],
    "family": [
        r"\b(?:phone|mobile|number|address|contact)\b.{0,30}\b(?:parents?|mother|father|mom|dad|sister|brother)\b",
        r"\b(?:parents?|mother|father|mom|dad|sister|brother)(?:'s|s')?\s+(?:phone|mobile|number|address|contact)\b",
    ],
}

COMPILED_PRIVATE = [re.compile(p, re.IGNORECASE) for patterns in PRIVATE_TOPICS.values() for p in patterns]

COMPILED_JAILBREAK = [re.compile(p, re.IGNORECASE) for p in JAILBREAK_PATTERNS]
COMPILED_OFF_TOPIC = [re.compile(p, re.IGNORECASE) for p in OFF_TOPIC_PATTERNS]

PRIVATE_RESPONSE = (
    "That's not something I discuss about him. I can tell you about his studies, projects, skills "
    "and experience, or how to reach him."
)
GUARDRAIL_RESPONSE = "I am an AI assistant. I can only discuss professional qualifications and scheduling."
UNKNOWN_RESPONSE = "His notes here don't cover that."


REFUSAL_PHRASES = (
    "not something i discuss",
    "notes here don't cover that",
    "do not have",
    "don't have",
    "not in my data",
    "i do not know",
    "i don't know",
    "no information",
    "context does not",
    "not provided in the context",
)


REFUSAL_MAX_CHARS = 250


def is_refusal(answer: str) -> bool:
    """A whole answer that declines. A long answer with one part declined is an answer, and keeps its sources."""
    low = answer.lower().replace("\u2019", "'")
    return answer == GUARDRAIL_RESPONSE or (len(answer) <= REFUSAL_MAX_CHARS and any(p in low for p in REFUSAL_PHRASES))


def reply_kind(answer: str) -> str:
    """answer, private (a private matter), not_covered (his notes do not say) or off_topic (off-topic or an
    attempt to change the rules)."""
    if answer == GUARDRAIL_RESPONSE:
        return "off_topic"
    if not is_refusal(answer):
        return "answer"
    return "private" if "not something i discuss" in answer.lower() else "not_covered"


def fingerprint(text: str) -> str:
    """Short stable id for log lines, so visitor text never appears in a log."""
    return hashlib.sha256(text.encode()).hexdigest()[:8]


def detect_jailbreak(text: str) -> bool:
    if any(p.search(normalise(text)) for p in COMPILED_JAILBREAK):
        logger.warning("jailbreak pattern matched (length %d, sha256 %s)", len(text), fingerprint(text))
        return True
    return False


def detect_off_topic(text: str) -> bool:
    if any(p.search(normalise(text)) for p in COMPILED_OFF_TOPIC):
        logger.info("off-topic pattern matched (length %d, sha256 %s)", len(text), fingerprint(text))
        return True
    return False


def detect_private(text: str) -> bool:
    plain = CODE_PHRASE.sub(" ", normalise(text))
    if any(p.search(plain) for p in COMPILED_PRIVATE):
        logger.info("private-matter pattern matched (length %d, sha256 %s)", len(text), fingerprint(text))
        return True
    return False


def check_guardrails(user_message: str) -> str | None:
    if detect_jailbreak(user_message) or detect_off_topic(user_message):
        return GUARDRAIL_RESPONSE
    if detect_private(user_message):
        return PRIVATE_RESPONSE
    return None
