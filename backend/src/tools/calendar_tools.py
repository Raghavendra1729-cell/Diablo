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
SLOTS_TTL_S = 60

# Each Cal.com v2 endpoint group has its own API version header.
_SLOTS_VERSION = "2024-09-04"
_BOOKINGS_VERSION = "2026-02-25"

_http_client: httpx.AsyncClient | None = None
_slots_cache: dict[str, tuple[float, ToolResult]] = {}
_slots_fetching: dict[str, asyncio.Task] = {}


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


def _failed(action: str, exc: Exception) -> ToolResult:
    """Cal.com's answer stays in the server log; the model and the visitor get a plain message."""
    if isinstance(exc, httpx.HTTPStatusError):
        logger.warning(
            "cal.com %s failed: status %s, body %s", action, exc.response.status_code, exc.response.text[:300]
        )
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


async def check_availability(date: str) -> ToolResult:
    if not settings.booking_enabled:
        return _unavailable()
    day = _parse_date(date)
    if day is None:
        return ToolResult(
            success=False, error="invalid_date", message=f"Invalid date format: '{date}'. Please use YYYY-MM-DD."
        )
    if (problem := _outside_window(day)) is not None:
        return problem

    key = day.isoformat()
    hit = _slots_cache.get(key)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    task = _slots_fetching.get(key)
    if task is None or task.done():
        task = _slots_fetching[key] = asyncio.ensure_future(_fetch_slots(day))
    result = await asyncio.shield(task)
    _slots_fetching.pop(key, None)
    if result.success:
        if len(_slots_cache) > 256:
            _slots_cache.clear()
        _slots_cache[key] = (time.monotonic() + SLOTS_TTL_S, result)
    return result


async def _fetch_slots(day: Date) -> ToolResult:
    iso_day = day.isoformat()
    start = datetime(day.year, day.month, day.day, tzinfo=IST)
    end = start.replace(hour=23, minute=59, second=59)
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
        return _failed("check availability", e)

    entries: list = []
    if isinstance(body, dict):
        for value in body.values():
            if isinstance(value, list):
                entries.extend(value)
    elif isinstance(body, list):
        entries.extend(body)

    slots: list[str] = []
    for entry in entries:
        try:
            local = datetime.fromisoformat(entry.get("start", "").replace("Z", "+00:00")).astimezone(IST)
        except (ValueError, AttributeError):
            continue
        if local.date() == day:
            slots.append(local.strftime("%H:%M"))

    message = f"Found {len(slots)} available slots on {iso_day}." if slots else f"No slots available on {iso_day}."
    return ToolResult(success=True, data={"date": iso_day, "slots": slots, "count": len(slots)}, message=message)


def _bad(error: str, message: str) -> ToolResult:
    return ToolResult(success=False, error=error, message=message)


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
            logger.warning("cal.com booking rejected: status 422, body %s", response.text[:300])
            return _bad("validation_error", "The calendar rejected those booking details.")
        response.raise_for_status()
        data = response.json()
    except Exception as e:
        return _failed("book that slot", e)

    booking = data.get("data", data)
    clear_slots_cache()
    return ToolResult(
        success=True,
        data={
            "booking_id": str(booking.get("uid") or booking.get("id") or "unknown"),
            "date": date,
            "time": time,
            "email": email,
            "meet_url": booking.get("meetingUrl", ""),
        },
        message=f"Interview confirmed for {date} at {time}. Confirmation sent to {email}.",
    )
