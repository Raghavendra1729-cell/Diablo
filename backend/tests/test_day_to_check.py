"""Which day a visitor's question about free times means, and which messages stay with the model."""

from datetime import date, datetime, timezone

import pytest

from src.services.booking import day_to_check
from src.tools import calendar_tools

SATURDAY = date(2026, 12, 26)


@pytest.mark.parametrize(
    "message, day",
    [
        ("Is 4 pm free?", "2026-12-26"),
        ("Is 4 pm free today?", "2026-12-26"),
        ("Is 4 pm free tomorrow?", "2026-12-27"),
        ("is he free tomorrow at 16:00", "2026-12-27"),
        ("Is he free on Monday?", "2026-12-28"),
        ("What about 4:30pm on Friday?", "2027-01-01"),
        ("Is 4 pm free on 28 December?", "2026-12-28"),
        ("Is 4 pm on Monday, 28th Dec free?", "2026-12-28"),
        ("Is January 3rd at 4 pm available?", "2027-01-03"),
        ("Is 4 pm free on 2026-12-30?", "2026-12-30"),
        ("I\u2019d like to book a call tomorrow", "2026-12-27"),
        ("Is 4 pm free on 3 October?", "2026-10-03"),
        ("Is 4 pm free on 1 May 2027?", "2027-05-01"),
    ],
)
def test_a_clear_question_gives_the_day_to_look_up(message, day):
    assert day_to_check(message, [], SATURDAY) == date.fromisoformat(day)


@pytest.mark.parametrize(
    "message",
    [
        "Is 4 pm free on Saturday?",  # today or next week
        "Is 4 pm free next Monday?",
        "Is 4 pm free on Monday or Tuesday?",
        "Is 4 pm free on Sunday 28 December?",  # that is a Monday
        "Is 4 pm free on 31 February?",
        "Is 4 pm free on 5/1?",
        "Is 4 pm EST free tomorrow?",
        "Is 4 free tomorrow?",
        "Is he available?",  # for work, not for a call
        "Is 4 pm free tomorrow, and does he know Rust?",
        "4 pm",  # may answer "what time suits you?"
        "tomorrow",
    ],
)
def test_an_unclear_message_stays_with_the_model(message):
    assert day_to_check(message, [], SATURDAY) is None


def test_a_time_without_a_day_means_the_day_the_last_reply_named():
    replies = [
        "Monday 28 December has free times. Pick one below.",
        "Saturday 26 December has no free times. The next free day is Tuesday 29 December. Pick a time below.",
        "He wrote it in C++, indexed 2026-12-23.",
    ]
    assert day_to_check("Is 4 pm free?", replies, SATURDAY) == date(2026, 12, 29)
    assert day_to_check("Is 4 pm free tomorrow?", replies, SATURDAY) == date(2026, 12, 27)
    assert day_to_check("Is 4 pm free?", ["Friday 25 December has free times."], SATURDAY) == SATURDAY


@pytest.mark.parametrize("utc_minute, day", [(29, "2026-12-27"), (30, "2026-12-28")])
def test_tomorrow_follows_the_date_in_india(monkeypatch, utc_minute, day):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 26, 18, utc_minute, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(calendar_tools, "datetime", Clock)
    assert day_to_check("Is 4 pm free tomorrow?", [], calendar_tools.today_ist()) == date.fromisoformat(day)
