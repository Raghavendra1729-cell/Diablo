import re
from typing import Literal

from pydantic import Field, field_validator, model_validator

from src.llm.schemas import TIME_PATTERN, DATE_PATTERN, StrictModel

MAX_QUESTION_CHARS = 2000
MAX_ANSWER_CHARS = 12000
MAX_JOB_CHARS = 8000


class Message(StrictModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=MAX_ANSWER_CHARS)

    @model_validator(mode="after")
    def user_turns_are_short(self):
        if self.role == "user" and len(self.content) > MAX_QUESTION_CHARS:
            raise ValueError(f"a user message is at most {MAX_QUESTION_CHARS} characters")
        return self


class ChatRequest(StrictModel):
    message: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)
    history: list[Message] = Field(default_factory=list, max_length=20)
    channel: Literal["voice", "web"] = "web"


class MatchRequest(StrictModel):
    text: str = Field(min_length=1, max_length=MAX_JOB_CHARS)


class CalendarUI(StrictModel):
    type: Literal["calendar"]


class ConfirmUI(StrictModel):
    """The reply asks for a yes before it books; the page shows a button for it."""

    type: Literal["confirm"]


class BookingUI(StrictModel):
    type: Literal["booking"]
    date: str = Field(pattern=DATE_PATTERN)
    slots: list[str] = Field(max_length=48)

    @field_validator("slots")
    @classmethod
    def validate_slots(cls, values: list[str]) -> list[str]:
        if any(not re.fullmatch(TIME_PATTERN, value) for value in values):
            raise ValueError("slots must use HH:MM")
        return values


class BookingDetails(StrictModel):
    booking_id: str
    date: str
    time: str
    email: str
    meet_url: str = ""


class ChatResponse(StrictModel):
    response: str
    ui: CalendarUI | ConfirmUI | BookingUI | None = None
    booking_confirmed: bool = False
    booking_details: BookingDetails | None = None
    truncated: bool = False
