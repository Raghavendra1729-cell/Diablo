import asyncio
import logging
import re
import time
from datetime import date as Date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

from src.config import settings
from src.tools.base import ToolResult

logger = logging.getLogger(__name__)

IST = ZoneInfo("Asia/Kolkata")
BOOKING_WINDOW_DAYS = 60
LOOK_AHEAD_DAYS = 14
SLOTS_TTL_S = 60

# Each Cal.com v2 endpoint group has its own API version header.
_SLOTS_VERSION = "2024-09-04"
_BOOKINGS_VERSION = "2026-02-25"

_http_client: httpx.AsyncClient | None = None
# Days that have free slots: "YYYY-MM-DD" to its "HH:MM" start times, IST.
OpenDays = dict[str, list[str]]
_slots_cache: dict[tuple[Date, Date], tuple[float, OpenDays]] = {}
_slots_fetching: dict[tuple[Date, Date], asyncio.Task] = {}


def _get_http_client() -> httpx.AsyncClient:
    global _http_client
    if _http_client is None or _http_client.is_closed:
        _http_client = httpx.AsyncClient(timeout=15.0)
    return _http_client


async def close_http_client() -> None:
    global _http_client
    if _http_client is not None and not _http_client.is_closed:
        await _http_client.aclose()
        _http_client = None


def clear_slots_cache() -> None:
    _slots_cache.clear()
    _slots_fetching.clear()


def today_ist() -> Date:
    return datetime.now(IST).date()


def spoken_day(iso_day: str) -> str:
    """'2026-12-27' becomes 'Sunday 27 December'."""
    return Date.fromisoformat(iso_day).strftime("%A %-d %B")


def format_voice_slots(slots: list[str]) -> str:
    """'04:30, 05:00' becomes '4:30 AM, 5:00 AM' so text to speech reads it well."""
    nice = []
    for s in slots:
        try:
            nice.append(datetime.strptime(s, "%H:%M").strftime("%-I:%M %p"))
        except ValueError:
            nice.append(s)
    return ", ".join(nice) if nice else "None available"


def _unavailable() -> ToolResult:
    return ToolResult(success=False, error="calendar_unavailable", message="Booking is unavailable right now.")


def _headers(version: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {settings.cal_api_key}",
        "cal-api-version": version,
        "Content-Type": "application/json",
    }


_EMAIL = re.compile(r"[^\s\"'<>]+@[^\s\"'<>]+")


def _body(response: httpx.Response) -> str:
    """The start of Cal.com's error body for the log. It can repeat the visitor's email, which stays out of logs."""
    return _EMAIL.sub("[email]", response.text[:2000])[:300]


def _failed(action: str, exc: Exception) -> ToolResult:
    """Cal.com's answer stays in the server log; the model and the visitor get a plain message."""
    if isinstance(exc, httpx.HTTPStatusError):
        logger.warning("cal.com %s failed: status %s, body %s", action, exc.response.status_code, _body(exc.response))
        error = "api_error"
    else:
        logger.warning("cal.com %s failed: %s", action, exc)
        error = "system_error"
    return ToolResult(success=False, error=error, message=f"The calendar could not {action}.")


def _parse_date(value: str) -> Date | None:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def _outside_window(day: Date) -> ToolResult | None:
    today = today_ist()
    if today <= day <= today + timedelta(days=BOOKING_WINDOW_DAYS):
        return None
    return ToolResult(
        success=False,
        error="date_out_of_window",
        message=f"Pick a date from today up to {BOOKING_WINDOW_DAYS} days ahead.",
    )


def _slots_result(day: str, slots: list[str], message: str) -> ToolResult:
    return ToolResult(success=True, data={"date": day, "slots": slots, "count": len(slots)}, message=message)


async def check_availability(date: str) -> ToolResult:
    """The free slots on exactly this day."""
    if not settings.booking_enabled:
        return _unavailable()
    day = _parse_date(date)
    if day is None:
        return ToolResult(
            success=False, error="invalid_date", message=f"Invalid date format: '{date}'. Please use YYYY-MM-DD."
        )
    if (problem := _outside_window(day)) is not None:
        return problem
    days = await _open_days(day, day)
    if days is None:
        return ToolResult(success=False, error="api_error", message="The calendar could not check availability.")
    iso_day = day.isoformat()
    slots = days.get(iso_day, [])
    found = f"Found {len(slots)} available slots on {iso_day}." if slots else f"No slots available on {iso_day}."
    return _slots_result(iso_day, slots, found)


async def check_availability_from(date: str) -> ToolResult:
    """The free slots on this day or, when it has none, on the next day that does. Late in the evening today is
    always full, and "no slots today" is no answer for somebody who only asked to book a call."""
    asked = await check_availability(date)
    if not asked.success or asked.data["slots"]:
        return asked
    day = _parse_date(date)
    last = min(day + timedelta(days=LOOK_AHEAD_DAYS), today_ist() + timedelta(days=BOOKING_WINDOW_DAYS))
    days = await _open_days(day + timedelta(days=1), last) if day < last else None
    if not days:
        return asked
    next_day = min(days)
    return _slots_result(next_day, days[next_day], f"{asked.message} The next day with free slots is {next_day}.")


async def _open_days(first: Date, last: Date) -> OpenDays | None:
    """The days from first to last that have free slots. Cached for a minute, and visitors who ask while a
    lookup is running share it."""
    key = (first, last)
    hit = _slots_cache.get(key)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    task = _slots_fetching.get(key)
    if task is None or task.done():
        task = _slots_fetching[key] = asyncio.ensure_future(_fetch_open_days(first, last))
    days = await asyncio.shield(task)
    _slots_fetching.pop(key, None)
    if days is not None:
        if len(_slots_cache) > 256:
            _slots_cache.clear()
        _slots_cache[key] = (time.monotonic() + SLOTS_TTL_S, days)
    return days


async def _fetch_open_days(first: Date, last: Date) -> OpenDays | None:
    start = datetime(first.year, first.month, first.day, tzinfo=IST)
    end = datetime(last.year, last.month, last.day, 23, 59, 59, tzinfo=IST)
    try:
        response = await _get_http_client().get(
            f"{settings.cal_base_url}/slots",
            params={
                "eventTypeId": int(settings.cal_event_type_id),
                "start": start.isoformat(),
                "end": end.isoformat(),
            },
            headers=_headers(_SLOTS_VERSION),
        )
        response.raise_for_status()
        body = response.json().get("data", {})
    except Exception as e:
        _failed("check availability", e)
        return None

    groups = body.values() if isinstance(body, dict) else [body]
    entries = [entry for group in groups if isinstance(group, list) for entry in group]
    days: OpenDays = {}
    for entry in entries:
        try:
            local = datetime.fromisoformat(entry.get("start", "").replace("Z", "+00:00")).astimezone(IST)
        except (ValueError, AttributeError):
            continue
        if first <= local.date() <= last:
            days.setdefault(local.date().isoformat(), []).append(local.strftime("%H:%M"))
    return days


def _bad(error: str, message: str) -> ToolResult:
    return ToolResult(success=False, error=error, message=message)


def day_can_be_booked(date: str) -> bool:
    day = _parse_date(date)
    return day is not None and _outside_window(day) is None


def _made_booking(response: httpx.Response) -> dict | None:
    """The booking in Cal.com's answer, or None when the answer has no booking id."""
    try:
        body = response.json()
    except ValueError:
        return None
    made = body.get("data", body) if isinstance(body, dict) else body
    if isinstance(made, list) and made:
        made = made[0]
    return made if isinstance(made, dict) and (made.get("uid") or made.get("id")) else None


def _maybe_booked() -> ToolResult:
    return _bad(
        "no_answer",
        "The calendar did not answer clearly, so I cannot say whether the booking was made. "
        "Look for a confirmation email before you try again.",
    )


async def book_slot(date: str, time: str, email: str, name: str = "Interviewer") -> ToolResult:
    day = _parse_date(date)
    if day is None:
        return _bad("invalid_date", f"Date '{date}' is not in YYYY-MM-DD format.")
    if day < today_ist():
        return _bad("past_date", "Cannot book in the past. Please choose a future date.")
    if (problem := _outside_window(day)) is not None:
        return problem
    if not re.fullmatch(r"\d{2}:\d{2}", time):
        return _bad("invalid_time", f"Time '{time}' must be HH:MM format (e.g. 14:00).")
    if "@" not in email or "." not in email.split("@")[-1]:
        return _bad("invalid_email", f"'{email}' does not look like a valid email address.")
    if not name.strip():
        return _bad("missing_name", "A name is required to complete the booking.")
    if not settings.booking_enabled:
        return _unavailable()

    try:
        start = datetime.strptime(f"{date} {time}", "%Y-%m-%d %H:%M").replace(tzinfo=IST)
    except ValueError:
        return _bad("invalid_datetime", f"Invalid date ({date}) or time ({time}) format. Use YYYY-MM-DD and HH:MM.")

    payload = {
        "eventTypeId": int(settings.cal_event_type_id),
        "start": start.isoformat(),
        "attendee": {"name": name, "email": email, "timeZone": "Asia/Kolkata", "language": "en"},
    }
    try:
        response = await _get_http_client().post(
            f"{settings.cal_base_url}/bookings", headers=_headers(_BOOKINGS_VERSION), json=payload
        )
        if response.status_code in (400, 409):
            clear_slots_cache()
            return _bad("slot_unavailable", "That slot is no longer available. Please choose another time.")
        if response.status_code == 422:
            logger.warning("cal.com booking rejected: status 422, body %s", _body(response))
            return _bad("validation_error", "The calendar rejected those booking details.")
        response.raise_for_status()
    except httpx.ReadTimeout as e:
        # The request was sent, so Cal.com may have made the booking.
        clear_slots_cache()
        logger.warning("cal.com did not answer a booking in time: %s", type(e).__name__)
        return _maybe_booked()
    except Exception as e:
        return _failed("book that slot", e)

    clear_slots_cache()
    booking = _made_booking(response)
    if booking is None:
        logger.warning("cal.com booking answer has no booking id: status %s", response.status_code)
        return _maybe_booked()
    return ToolResult(
        success=True,
        data={
            "booking_id": str(booking.get("uid") or booking.get("id")),
            "date": date,
            "time": time,
            "email": email,
            "meet_url": str(booking.get("meetingUrl") or ""),
        },
        message=f"Interview confirmed for {date} at {time}. Confirmation sent to {email}.",
    )
