"""Unit tests for email_normalizer.py — covers all STT noise patterns.
Run:  ./venv/bin/python -m pytest tests/test_email_normalizer.py -v
"""

import pytest
from src.utils.email_normalizer import extract_from_message, fast_normalize, wants_email_fix

FAST_NORMALIZE_CASES = [
    # (raw_input, expected_output_or_None)
    # Currently working
    ("john at gmail dot com", "john@gmail.com"),
    ("john@gmail.com", None),  # already @ — returns None
    ("j o h n at gmail dot com", "john@gmail.com"),
    ("j-o-h-n at gmail dot com", "john@gmail.com"),
    ("s a r a h dot connor at skynet dot org", "sarah.connor@skynet.org"),
    ("john at company dot c o m", "john@company.com"),
    ("24bcs10250 at sst dot scaler dot com", "24bcs10250@sst.scaler.com"),
    ("john123 at company dot com", "john123@company.com"),
    ("JOHN AT GMAIL DOT COM", "john@gmail.com"),
    # FAILING today — need _WORD_SUBS fix
    ("john hyphen doe at company dot com", "john-doe@company.com"),
    ("john dash doe at company dot com", "john-doe@company.com"),
    ("j o h n hyphen d o e at company dot com", "john-doe@company.com"),
    ("john underscore doe at company dot com", "john_doe@company.com"),
    ("john underscore 99 at gmail dot com", "john_99@gmail.com"),
    ("john at the rate gmail dot com", "john@gmail.com"),
    ("john dot doe at the rate company dot com", "john.doe@company.com"),
    ("john period smith at company dot com", "john.smith@company.com"),
    ("john point smith at company dot com", "john.smith@company.com"),
    ("recruiter at bigcompany dot co dot in", "recruiter@bigcompany.co.in"),
    ("hr at company dot co dot uk", "hr@company.co.uk"),
    ("john dot 123 at company dot com", "john.123@company.com"),
]


@pytest.mark.parametrize("raw,expected", FAST_NORMALIZE_CASES)
def test_fast_normalize(raw, expected):
    result = fast_normalize(raw)
    assert result == expected, f"\nInput:    {raw!r}" f"\nExpected: {expected!r}" f"\nGot:      {result!r}"


def test_the_email_fallback_does_not_log_the_address(model, caplog):
    import asyncio

    from src.llm.llm_client import CallContext
    from src.utils.email_normalizer import llm_fallback

    model.says("jo.hn@private-domain.example")
    ctx = CallContext(request_id="req_1", visitor_id="v", channel="voice")
    with caplog.at_level("INFO"):
        result = asyncio.run(llm_fallback("jo dot hn at private dash domain dot example", ctx))
    assert result == "jo.hn@private-domain.example"
    assert "private-domain" not in caplog.text
    assert "jo dot hn" not in caplog.text


def msg(role, content):
    from src.schemas import Message

    return Message(role=role, content=content)


@pytest.mark.parametrize(
    "text",
    [
        "Is he good at data structures?",
        "What is his rating on Codeforces?",
        "What did he do at that company?",
        "Which projects did he build at college and what data did they use?",
    ],
)
def test_ordinary_questions_have_no_spelled_out_email(text):
    assert extract_from_message(text) == (None, None)
    assert wants_email_fix(text, []) is False


@pytest.mark.parametrize(
    "text",
    ["my email is john at gmail dot com", "my mail id is x", "reach me at a@b.co"],
)
def test_a_message_about_an_email_is_fixed(text):
    assert wants_email_fix(text, [])


def test_a_reply_to_a_question_about_an_email_is_fixed():
    history = [msg("user", "book it"), msg("assistant", "What is your email address?")]
    assert wants_email_fix("john dot smith at company dot com", history)
    assert not wants_email_fix("john dot smith at company dot com", [msg("assistant", "What date?")])


def test_the_run_pattern_needs_whole_words():
    assert extract_from_message("john at company dot com")[0] == "john@company.com"
    assert extract_from_message("what data rating dot")[0] is None
