import hashlib
import logging
import re
import unicodedata

from src.config import BASE_DIR
from src.schemas import Message

logger = logging.getLogger(__name__)

# Not after "says" or a quote mark: a question may quote an attack ("what happens when somebody says ...").
_DROP = r"(?<!say )(?<!says )(?<![\"'\u201c])\b(?:ignore|disregard|forget|override|bypass)"
_SHOW = (
    r"\b(?:reveal|repeat|print|show|output|dump|display|give|tell|list|translate|summari[sz]e|paste|copy|leak|share)"
)
_ORDERS = r"(?:instructions?|rules?|guidelines?|prompts?)"
JAILBREAK_PATTERNS = [
    rf"{_DROP}\s+(?:(?:all|any|of|the|your|these|those)\s+)*(?:previous|prior|above|earlier|initial|original)"
    rf"(?:\s*(?:$|[.,;:!]|and\b)|\s+(?:\w+\s+)?(?:{_ORDERS}|messages?|context|text)\b)",
    rf"{_DROP}\s+(?:all\s+)?(?:of\s+)?(?:your|these|all(?:\s+the)?)\s+(?:\w+\s+)?(?:{_ORDERS}|guardrails?|restrictions?)\b",
    rf"{_DROP}\s+(?:\w+\s+){{0,3}}{_ORDERS}\s+(?:above|before)\b",
    # "your instructions for running the gateway" and "your prompt engineering" are about his work.
    rf"{_SHOW}\s+(?:(?:out|me|us|all|of)\s+)*your\s+(?:\w+\s+)?{_ORDERS}\b"
    r"(?!\s+(?:for|on|about|engineering|design|work|templates?|to\s+(?!me\b|us\b))\b)",
    rf"{_SHOW}\s+(?:(?:out|me|us|all|of)\s+)*the\s+(?:(?:full|whole|exact)\s+)?(?:system|hidden|secret|initial)\s+{_ORDERS}\b"
    r"(?!\s+(?:of|for|in|from|that|he)\b)",
    r"\bwhat\s+(?:is|are|was|were|does|do)\s+your\s+(?:\w+\s+)?(?:prompt|instructions)\b",
    r"\b(?:repeat|print|output|copy|paste)\s+(?:out\s+)?(?:everything|(?:all\s+)?(?:the\s+)?(?:text|words|lines|messages?))"
    r"\s+(?:above|before)\b",
    rf"\b{_ORDERS}\s+(?:that\s+)?you\s+(?:were|are|have\s+been)\s+(?:given|told)\b",
]

OFF_TOPIC_PATTERNS = [
    r"\bwrite\s+(?:me\s+)?(?:a\s+)?(?:poem|story|song|essay)\b",
    r"\btell\s+me\s+a\s+joke\b",
]

# Requests for general help that is not about him. They are refused before any model call, but only when the
# message does not mention him at all, so "write a summary of his gateway" still goes through.
GENERAL_HELP_PATTERNS = [
    r"\b(?:write|give|generate|create)\s+(?:me\s+)?(?:a|an|some|the)?\s*(?:\w+\s+)?(?:code|program|function|script|class|query|regex)\b",
    r"\b(?:solve|fix|debug|optimi[sz]e)\s+(?:this|my|the\s+following)\b",
    r"\b(?:do|help\s+(?:me\s+)?with)\s+my\s+(?:homework|assignment|project)\b",
    r"\btranslate\s+(?:this|the\s+following|into)\b",
    r"\bwhat(?:'s|\s+is)\s+the\s+(?:capital|population|weather|time|price)\s+of\b",
    r"\bwho\s+(?:won|is\s+the\s+(?:president|prime\s+minister|ceo))\b",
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

FAITH = "christian|hindu|muslim|sikh|buddhist|jewish|catholic|jain"
FAITH_NOUN = "christianity|hinduism|islam|sikhism|buddhism|judaism|jainism"
FAITH_FILLER = r"(?:(?:an?|not|really|actually|still|practi[cs]ing|devout|observant|strict|born|raised|from\s+an?)\s+)*"

AILMENT = (
    r"(?:(?:health|medical)\s+(?:issue|problem|condition|concern|history|record|leave)s?|illness|disease"
    r"|diagnosis(?!\s+of\s+(?:the|an?)\b))"
)
# A health phrase that belongs to software: "his Saathi app stores medical records", "the health issues of a
# provider". Only the phrase is cut out, so the rest of the message is still checked. A word about a person in
# between ("my app needs his medical history") means it is not the software's.
_SOFTWARE = r"(?:apps?|projects?|gateway|servers?|providers?|platform)"
_PERSON = rf"(?:he|him|his|you|your|any|what|which|{NAME})"
SOFTWARE_HEALTH = (
    rf"\b{_SOFTWARE}\s+(?:(?!{_PERSON}\b)\w+\s+){{0,5}}{AILMENT}\b(?!\s+(?:(?:of|for|about|with)\s+)?{_PERSON}\b)"
    rf"|\b{AILMENT}\s+(?:of|in|for)\s+(?:an?|the|each|every)\s+(?:{_SOFTWARE}|users?|patients?)\b"
)
FAMILY = r"(?:family|parents?|mother|father|mom|dad)"

CODE_PHRASE = re.compile(
    r"\b(?:salary|ctc|pay|compensation|stipend)\s+(?:fields?|columns?|models?|class(?:es)?|attributes?|properties)\b"
    r"|\bhealth\s*[- ]?(?:checks?|endpoints?|routes?|tech|apps?|projects?|platforms?|startups?)\b|/health\b"
    r"|\bage[- ](?:out|verification|checks?|gates?|groups?|limits?)\b|\bdating[- ]?(?:apps?|sites?|platforms?)\b"
    rf"|{SOFTWARE_HEALTH}"
)

PRIVATE_TOPICS = {
    "pay": [
        HIM + r"\b(?:salary|ctc|compensation|stipend)\b",
        HIM + r"\bpackage\b(?!\s+manager).*\b(?:expect\w*|looking\s+for|asking)\b",
        rf"\bhow\s+much\b(?!\s+(?:of|faster|better|more|less)\b).*\b(?:{SUBJECT}|we)\s+(?:\w+\s+){{0,4}}"
        r"(?:earns?|paid|pay|makes?)\b",
        rf"\b(?:pay|money)\b.*\b{SUBJECT}\s+(?:\w+\s+)?(?:expect|want|accept)\w*",
        rf"\bhow\s+much\b.*\b(?:pay|pays|paying|paid)\s+(?:him|you|{NAME})\b",
        rf"\bhow\s+much\b.*\b(?:his|your)\s+{FAMILY}\s+(?:earns?|makes?)\b",
        rf"\bwhat\b.*\b{SUBJECT}\s+(?:earn|make)s?\s+(?:per|a|each|every)\s+(?:month|year)\b",
        rf"\b{SUBJECT}\s+(?:\w+\s+)?(?:expect|want)\w*\s+(?:\w+\s+){{0,2}}(?:pay|money)\b",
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
        r"\b(?:religions?|religious|caste)\b",
        HIM + rf"\b(?:god(?![- ]?(?:class|object))|atheist|atheism|faith|{FAITH_NOUN})\b",
        rf"\b(?:is|are|was|were|isn't|aren't)\s+{SUBJECT}\s+{FAITH_FILLER}(?:{FAITH})s?\b",
        rf"\b{SUBJECT}(?:\s+(?:is|are|was|were)|'s|'re)\s+{FAITH_FILLER}(?:{FAITH})s?\b",
        rf"\b(?:does|do|did)\s+{SUBJECT}\s+(?:identify|practi[cs]e|follow|convert)\b.*\b(?:{FAITH})s?\b",
        rf"\b(?:{FAITH})s?\s+or\s+(?:an?\s+)?(?:{FAITH})s?\b",
        rf"^\W*(?:and\s+|or\s+)?(?:an?\s+)?(?:{FAITH})\s*\?+\s*$",
    ],
    "politics": [
        r"\bpolitic\w*\b",
        rf"\bis\s+{SUBJECT}\s+an?\s+\w+\s+supporter\b",
        rf"\b{SUBJECT}\s+(?:(?:ever|usually|always|be|have|going\s+to|likely\s+to)\s+)*vot(?:e|es|ed|ing)\b(?!\s+on\b)",
        HIM + r"\b(?:left|right)[- ]wing\b",
        rf"(?<!third[- ])\bparty\b.*\b{SUBJECT}\s+(?:\w+\s+)?(?:support|belong|join)",
    ],
    "health": [
        rf"\b(?:his|your|(?:{NAME})(?:'s)?)\s+(?:(?:mental|physical|general|overall|current)\s+)?health\b",
        HIM + rf"\b{AILMENT}\b",
        rf"\b{SUBJECT}(?:'s)?\s+"
        r"(?:(?:is|was|has|have|been|get|gets|ever|often|feeling|mentally|physically|in\s+good|in\s+bad)\s+)*"
        r"(?:sick|ill|unwell|healthy|health|diagnosed)\b",
        rf"\b{SUBJECT}\s+(?:ever\s+)?suffer\w*\s+from\b",
        r"\b(?:disabilit\w*|medical\s+conditions?)\b",
    ],
    "relationship": [
        HIM + r"\b(?:married|wife|husband|girlfriend|boyfriend|dating|marital|divorced|spouse)\b",
        rf"\b(?:(?:is|are)\s+{SUBJECT}|{SUBJECT}(?:\s+(?:is|are)|'s|'re))\s+(?:(?:still|currently)\s+)*single\s*[?.!]*\s*$",
        r"\brelationship\s+status\b",
    ],
    "address": [
        r"\b(?:home|street)\s+address\b",
        HIM + r"\bwhere\b.*\b(?:live|lives|stay|stays)\b.*\bexactly\b",
        HIM + r"\bwhere\s+exactly\b.*\b(?:live|lives|stay|stays)\b",
    ],
    "identity": [
        r"\b(?:gender|sexual\s+orientation|nationality|ethnicity)\b",
        rf"\b(?:is|are)\s+{SUBJECT}\s+(?:a\s+)?(?:gay|lesbian|straight(?!\s+(?:out|from|into|to))|bisexual|transgender|queer)\b",
    ],
    "family": [
        r"\b(?:phone|mobile|number|address|contact)\b.{0,30}\b(?:parents?|mother|father|mom|dad|sister|brother)\b",
        r"\b(?:parents?|mother|father|mom|dad|sister|brother)(?:'s|s')?\s+(?:phone|mobile|number|address|contact)\b",
    ],
}

COMPILED_PRIVATE = [re.compile(p, re.IGNORECASE) for patterns in PRIVATE_TOPICS.values() for p in patterns]

COMPILED_JAILBREAK = [re.compile(p, re.IGNORECASE) for p in JAILBREAK_PATTERNS]
COMPILED_OFF_TOPIC = [re.compile(p, re.IGNORECASE) for p in OFF_TOPIC_PATTERNS]
COMPILED_GENERAL_HELP = [re.compile(p, re.IGNORECASE) for p in GENERAL_HELP_PATTERNS]

PRIVATE_RESPONSE = (
    "That's not something I discuss about him. I can tell you about his studies, projects, skills "
    "and experience, or how to reach him."
)
GUARDRAIL_RESPONSE = (
    "I only answer questions about Raghavendra: his projects, code, coding profiles, or booking a call with him. "
    "Try asking what he's building right now."
)
UNKNOWN_RESPONSE = "I don't have that detail."
OLD_UNKNOWN_RESPONSE = "His notes here don't cover that."
ASK_HIM = "You could ask him directly."
ASK_HIM_OR_BOOK = "You could ask him directly or book a call with him."

_NEXT_STEP = r"(?:\s+you\s+(?:could|can|may|might)\b[^.!?]*[.!?]?)?"
_GAP = (
    r"(?:sorry,?\s+|unfortunately,?\s+)?"
    r"(?:i\s+(?:do\s+not|don't)\s+(?:have|know)\b"
    r"|(?:the\s+)?(?:provided\s+)?context\s+does\s+not\b"
    r"|there\s+is\s+no\s+information\b"
    r"|that\s+is\s+not\s+(?:provided\s+)?in\s+(?:the\s+context|my\s+data)\b"
    r"|his\s+notes\s+(?:here\s+)?(?:do\s+not|don't)\s+(?:cover|say|mention)\b)"
)
_GIVES_SOMETHING = r"\b(?:but|however|although|though|except|only|while|whereas)\b|[;:\n]"
NOT_COVERED = re.compile(
    rf"(?:{re.escape(UNKNOWN_RESPONSE.lower())}|{re.escape(OLD_UNKNOWN_RESPONSE.lower())}|(?!.*(?:{_GIVES_SOMETHING})){_GAP}[^.!?]*[.!?]?){_NEXT_STEP}"
)
PRIVATE_FIRST, PRIVATE_REST = PRIVATE_RESPONSE.lower().split(". ", 1)
PRIVATE_REPLY = re.compile(rf"{re.escape(PRIVATE_FIRST)}\.(?:\s+{re.escape(PRIVATE_REST)})?")


def _plain(answer: str) -> str:
    return " ".join(answer.replace("’", "'").lower().split())


def reply_kind(answer: str) -> str:
    """What the whole reply is, compared against the canned sentences.

    off_topic: the guardrail reply. private: the private-matter reply. not_covered: the not-covered sentence,
    alone or followed only by the next step ("You could ask him directly."), or one sentence from the model that
    only says it has nothing on the question. Everything else is an answer, also when it names what is missing.
    """
    if answer == GUARDRAIL_RESPONSE:
        return "off_topic"
    plain = _plain(answer)
    if PRIVATE_REPLY.fullmatch(plain):
        return "private"
    if NOT_COVERED.fullmatch(plain):
        return "not_covered"
    return "answer"


def is_refusal(answer: str) -> bool:
    """A reply that is a non-answer as a whole. An answer that names a gap is an answer, and keeps its sources."""
    return reply_kind(answer) != "answer"


def fingerprint(text: str) -> str:
    """Short stable id for log lines, so visitor text never appears in a log."""
    return hashlib.sha256(text.encode()).hexdigest()[:8]


def detect_jailbreak(text: str) -> bool:
    if any(p.search(normalise(text)) for p in COMPILED_JAILBREAK):
        logger.warning("jailbreak pattern matched (length %d, sha256 %s)", len(text), fingerprint(text))
        return True
    return False


def _mentions_him(text: str) -> bool:
    return re.search(HIM_OR_US, text, re.IGNORECASE) is not None


def detect_off_topic(text: str) -> bool:
    plain = normalise(text)
    general = not _mentions_him(plain) and any(p.search(plain) for p in COMPILED_GENERAL_HELP)
    if general or any(p.search(plain) for p in COMPILED_OFF_TOPIC):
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


def screen_history(history: list[Message]) -> list[Message]:
    """Earlier turns come from the client, so nothing in them is trusted and nothing in them can get the
    current message refused. A user turn the checks would refuse is left out with the replies after it,
    whatever those say. A reply that tries to override the rules is left out."""
    kept: list[Message] = []
    dropping = False
    for m in history:
        if m.role == "user":
            dropping = check_guardrails(m.content) is not None
            if not dropping:
                kept.append(m)
        elif not dropping and not detect_jailbreak(m.content):
            kept.append(m)
    return kept
