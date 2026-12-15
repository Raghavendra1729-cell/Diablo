import logging
import re

from src.llm.llm_client import CallContext, complete_chat
from src.utils.guardrails import fingerprint

logger = logging.getLogger(__name__)

# "email is X dot Y at Z dot com"
_EMAIL_PATTERN = re.compile(
    r"(?:email\s+(?:is|address\s+(?:is|would\s+be))?\s*[:=-]?\s*)"
    r"([a-zA-Z0-9\s.-]{5,100}(?:com|org|net|edu|io|co|ai|dev|app|in))\b",
    re.IGNORECASE,
)

# A run like "john dot smith at company dot com" anywhere in the message.
_SPELLED_OUT_RUN = re.compile(
    r"(?:^|\s)([a-zA-Z0-9][a-zA-Z0-9\s-]{1,50}\b(?:dot|at)\b[a-zA-Z0-9\s-]{1,50}\b(?:dot|at)\b[a-zA-Z0-9\s-]{1,50})",
    re.IGNORECASE,
)

_MENTIONS_EMAIL = re.compile(r"mail|@", re.IGNORECASE)


# Spoken symbols, replaced before spaces are removed.
_WORD_SUBS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\bat\s+the\s+rate\b", re.IGNORECASE), " at "),
    (re.compile(r"\bhyphen\b", re.IGNORECASE), "-"),
    (re.compile(r"\bdash\b", re.IGNORECASE), "-"),
    (re.compile(r"\bunderscore\b", re.IGNORECASE), "_"),
    (re.compile(r"\bslash\b", re.IGNORECASE), "/"),
    (re.compile(r"\bperiod\b", re.IGNORECASE), "."),
    (re.compile(r"\bpoint\b", re.IGNORECASE), "."),
    (re.compile(r"\bplus\b", re.IGNORECASE), "+"),
]


def wants_email_fix(message: str, history: list) -> bool:
    """Only a message that talks about an email, or answers a question about one, is worth fixing."""
    previous = next((m.content for m in reversed(history) if m.role == "assistant"), "")
    return bool(_MENTIONS_EMAIL.search(message) or _MENTIONS_EMAIL.search(previous))


def fast_normalize(raw: str) -> str | None:
    """Turns a spelled-out address into one, or None when that does not give a valid address."""
    if not raw or "@" in raw:
        return None

    text = raw.lower().strip()
    text = re.sub(r"[,?;:!]", " ", text)
    for pattern, replacement in _WORD_SUBS:
        text = pattern.sub(replacement, text)
    text = re.sub(r"\s*\.?\s*dot\s*\.?\s*", ".", text)
    text = re.sub(r"\s*\.?\s*\bat\b\s*\.?\s*", "@", text)
    # Letter-by-letter dashes ("j-o-h-n") are removed, a real separator ("john-doe") is kept.
    text = re.sub(r"\b(?:[a-z0-9]-)+[a-z0-9]\b", lambda m: m.group(0).replace("-", ""), text)
    text = text.replace(" ", "")
    while ".." in text:
        text = text.replace("..", ".")
    text = text.strip(".@")

    if "@" in text and "." in text.split("@")[-1]:
        return text
    return None


def extract_from_message(message: str) -> tuple[str | None, str | None]:
    """Returns (email, raw fragment): the fragment is what the model fallback gets when the email is None."""
    m = _EMAIL_PATTERN.search(message)
    if m:
        raw = m.group(1).strip()
        normalized = fast_normalize(raw)
        if normalized:
            return normalized, raw
        return None, raw

    m = _SPELLED_OUT_RUN.search(message)
    if m:
        raw = m.group(1).strip()
        if re.search(r"\b(dot|at)\b", raw.lower()):
            normalized = fast_normalize(raw)
            if normalized:
                return normalized, raw
            return None, raw

    return None, None


_EMAIL_PROMPT = (
    "You are an email address parser for voice transcription. "
    "The user spelled out or described their email address verbally. "
    "Convert it to a valid email address. "
    "Rules:\n"
    "- 'at' or 'at the rate' → @\n"
    "- 'dot' or 'period' or 'point' → .\n"
    "- 'hyphen' or 'dash' → -\n"
    "- 'underscore' → _\n"
    "- Spelled-out letters like 'j o h n' → 'john'\n"
    "- Dash-separated letters like 'j-o-h-n' → 'john'\n"
    "Output ONLY the email address with no spaces, no explanation, no quotes.\n"
    "If you cannot determine a valid email, output the word: UNKNOWN\n\n"
    "Examples:\n"
    "  'john hyphen doe at company dot com' → john-doe@company.com\n"
    "  'j o h n underscore doe at g mail dot com' → john_doe@gmail.com\n"
    "  'sarah dot connor at sky net dot org' → sarah.connor@skynet.org\n"
    "  'john at the rate gmail dot com' → john@gmail.com\n"
    "  'a b c 1 2 3 at example dot c o m' → abc123@example.com\n"
)


async def llm_fallback(raw: str, ctx: CallContext) -> str | None:
    try:
        reply = await complete_chat(
            "small",
            [
                {"role": "system", "content": _EMAIL_PROMPT},
                {"role": "user", "content": f"Convert to email: {raw}"},
            ],
            ctx=ctx,
            max_tokens=30,
            temperature=0.0,
        )
        result = re.sub(r"<think>.*?</think>", "", reply, flags=re.DOTALL).strip().lower()
        result = result.replace(" ", "").strip(".@\"'`")
        if "@" in result and "." in result.split("@")[-1]:
            logger.info("email fallback parsed an address (input sha256 %s)", fingerprint(raw))
            return result
        return None
    except Exception as e:
        logger.warning("email fallback failed: %s", type(e).__name__)
        return None
