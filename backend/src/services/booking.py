import datetime
import re

from src.config import settings
from src.llm.schemas import BookMeetingCall
from src.schemas import ChatResponse
from src.tools.base import ToolResult
from src.tools.calendar_tools import check_availability, today_ist

_YES = r"(?:yes|yeah|yep)(?:\s+please)?|confirm(?:ed)?|go\s+ahead|book\s+it|correct|that['’]s\s+(?:right|correct)"
_CONFIRMATION = re.compile(rf"\s*(?:{_YES})(?:[\s,.!]+(?:{_YES}))*[\s,.!]*", re.IGNORECASE)
_BOOKING_INTENT = re.compile(r"\b(?:book|schedule|interview|meeting|availability)\b", re.IGNORECASE)
_ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")


def format_voice_booking_msg(date: str, time_str: str, email: str, name: str) -> str:
    try:
        dt = datetime.datetime.strptime(date, "%Y-%m-%d")
        nice_date = "today" if dt.date() == today_ist() else dt.strftime("%A, %B %-d")
        nice_time = datetime.datetime.strptime(time_str, "%H:%M").strftime("%-I:%M %p")
        return (
            f"Booked! {nice_date} at {nice_time}. "
            f"Confirmation sent to {email}. "
            f"I look forward to speaking with you, {name}!"
        )
    except ValueError:
        return f"Booked! Confirmation sent to {email}. Looking forward to it!"


def is_explicit_confirmation(user_message: str) -> bool:
    return bool(_CONFIRMATION.fullmatch(user_message))


def was_asked(call: BookMeetingCall, previous_reply: str | None) -> bool:
    return previous_reply is not None and previous_reply.strip().endswith(confirmation_message(call))


def needs_calendar_ui(user_message: str, channel: str) -> bool:
    return (
        bool(settings.cal_api_key)
        and channel == "web"
        and bool(_BOOKING_INTENT.search(user_message))
        and not bool(_ISO_DATE.search(user_message))
    )


def confirmation_message(call: BookMeetingCall) -> str:
    args = call.arguments
    return (
        "Please confirm these interview details before I book them: "
        f"{args.date} at {args.time} for {args.name} ({args.email}). Is that correct?"
    )


async def slot_unavailable(date: str) -> ChatResponse:
    avail = await check_availability(date=date)
    if avail.success and avail.data and avail.data.get("slots"):
        slots_text = ", ".join(avail.data["slots"])
        return ChatResponse(
            response=f"That slot isn't available. Open slots on {date}: {slots_text}. Which works for you?"
        )
    return ChatResponse(response="That slot is no longer available. Please try another date or time.")


async def finish_booking(call: BookMeetingCall, result: ToolResult, channel: str) -> ChatResponse:
    args = call.arguments
    if result.success:
        message = result.message
        if channel == "voice":
            message = format_voice_booking_msg(args.date, args.time, result.data["email"], args.name)
        return ChatResponse(response=message, booking_confirmed=True, booking_details=result.data)
    if result.error == "slot_unavailable":
        return await slot_unavailable(args.date)
    return ChatResponse(response=result.message)
