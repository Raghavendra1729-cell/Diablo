"""Availability endpoints backed by Cal.com."""

import asyncio

import httpx

from src.config import settings
from src.services import status_service
from src.tools import calendar_tools
from src.tools.base import ToolResult
from src.tools.tool_executor import TOOLS
from tests.dates import DAY, day_in, slots_body

SLOTS_BODY = slots_body(DAY, ("04:30", "05:00"))


def test_availability_returns_slots_in_ist(client, cal_slots):
    cal_slots.mock(return_value=httpx.Response(200, json=SLOTS_BODY))
    resp = client.get("/v1/availability", params={"date": DAY})
    assert resp.status_code == 200
    assert resp.json() == {"date": DAY, "available_slots": ["10:00", "10:30"], "count": 2}


def test_availability_drops_slots_on_other_local_dates(client, cal_slots):
    body = {
        "data": {
            DAY: [
                {"start": f"{DAY}T20:00:00.000Z"},
                {"start": f"{DAY}T04:30:00.000Z"},
            ]
        }
    }
    cal_slots.mock(return_value=httpx.Response(200, json=body))
    resp = client.get("/v1/availability", params={"date": DAY})
    assert resp.json()["available_slots"] == ["10:00"]


def test_availability_with_no_slots(client, cal_slots):
    cal_slots.mock(return_value=httpx.Response(200, json={"data": {}}))
    resp = client.get("/v1/availability", params={"date": DAY})
    assert resp.json() == {"date": DAY, "available_slots": [], "count": 0}


def test_availability_cal_error_is_502_without_the_cal_body(client, cal_slots):
    cal_slots.mock(return_value=httpx.Response(500, text="upstream down"))
    resp = client.get("/v1/availability", params={"date": DAY})
    assert "upstream down" not in resp.text
    assert resp.status_code == 502
    assert resp.json() == {"detail": "The calendar could not check availability."}


def test_availability_requires_a_date(client):
    assert client.get("/v1/availability").status_code == 422


def test_calendar_slots_returns_slot_list(client, cal_slots):
    cal_slots.mock(return_value=httpx.Response(200, json=SLOTS_BODY))
    resp = client.get("/v1/calendar/slots", params={"date": DAY})
    assert resp.status_code == 200
    assert resp.json() == {"slots": ["10:00", "10:30"]}


def test_calendar_slots_cal_error_is_502_without_the_cal_body(client, cal_slots):
    cal_slots.mock(return_value=httpx.Response(500, text="upstream down"))
    resp = client.get("/v1/calendar/slots", params={"date": DAY})
    assert resp.status_code == 502
    assert resp.json() == {"detail": "The calendar could not check availability."}


def test_calendar_slots_bad_date_is_400(client):
    resp = client.get("/v1/calendar/slots", params={"date": "June tenth"})
    assert resp.status_code == 400
    assert "Invalid date format" in resp.json()["detail"]


def test_availability_bad_date_is_400(client):
    assert client.get("/v1/availability", params={"date": "June tenth"}).status_code == 400


def test_endpoints_say_booking_is_unavailable_without_a_cal_key(client, monkeypatch):
    monkeypatch.setattr(settings, "cal_api_key", "")
    for path in ("/v1/availability", "/v1/calendar/slots"):
        resp = client.get(path, params={"date": DAY})
        assert resp.status_code == 503
        assert resp.json() == {"detail": "Booking is unavailable right now."}


def test_tools_return_calendar_unavailable_without_a_cal_key(monkeypatch):
    monkeypatch.setattr(settings, "cal_api_key", "")
    calls = [
        calendar_tools.check_availability(DAY),
        calendar_tools.book_slot(DAY, "10:00", "asha@example.com", "Asha Rao"),
    ]
    for result in map(asyncio.run, calls):
        assert (result.success, result.error, result.message) == (
            False,
            "calendar_unavailable",
            "Booking is unavailable right now.",
        )


def test_slots_for_the_same_day_are_served_from_cache(client, cal_slots):
    cal_slots.mock(return_value=httpx.Response(200, json=SLOTS_BODY))
    first = client.get(f"/v1/calendar/slots?date={DAY}").json()
    second = client.get(f"/v1/calendar/slots?date={DAY}").json()
    assert first == second
    assert cal_slots.call_count == 1


def test_failed_lookups_are_not_cached(client, cal_slots):
    cal_slots.mock(side_effect=[httpx.Response(500, text="down"), httpx.Response(200, json=SLOTS_BODY)])
    assert client.get(f"/v1/calendar/slots?date={DAY}").status_code == 502
    assert client.get(f"/v1/calendar/slots?date={DAY}").status_code == 200


def test_a_booking_clears_the_slot_cache(cal_slots, cal_bookings):
    cal_slots.mock(return_value=httpx.Response(200, json=SLOTS_BODY))
    cal_bookings.mock(return_value=httpx.Response(201, json={"data": {"uid": "b1"}}))
    day = DAY
    asyncio.run(calendar_tools.check_availability(day))
    booked = asyncio.run(calendar_tools.book_slot(day, "10:00", "asha@example.com", "Asha Rao"))
    asyncio.run(calendar_tools.check_availability(day))
    assert booked.success
    assert cal_slots.call_count == 2


def test_the_slot_cache_is_keyed_by_date_only(cal_slots):
    cal_slots.mock(return_value=httpx.Response(200, json=SLOTS_BODY))
    asyncio.run(calendar_tools.check_availability(DAY))
    asyncio.run(calendar_tools.check_availability(DAY.replace("-0", "-")))
    assert [first.isoformat() for first, _ in calendar_tools._slots_cache] == [DAY]
    assert cal_slots.call_count == 1


def test_the_availability_routes_ignore_a_timezone_parameter(client, cal_slots):
    cal_slots.mock(return_value=httpx.Response(200, json=SLOTS_BODY))
    resp = client.get("/v1/availability", params={"date": DAY, "timezone": "America/New_York"})
    assert resp.json()["available_slots"] == ["10:00", "10:30"]
    assert cal_slots.calls.last.request.url.params["start"] == f"{DAY}T00:00:00+05:30"


def test_the_window_runs_from_today_to_sixty_days_ahead(client, cal_slots):
    cal_slots.mock(return_value=httpx.Response(200, json={"data": {}}))
    assert calendar_tools.BOOKING_WINDOW_DAYS == 60
    for path in ("/v1/availability", "/v1/calendar/slots"):
        assert client.get(path, params={"date": day_in(0)}).status_code == 200
        assert client.get(path, params={"date": day_in(60)}).status_code == 200
        for outside in (day_in(-1), day_in(61), "2099-06-10"):
            resp = client.get(path, params={"date": outside})
            assert resp.status_code == 400
            assert resp.json() == {"detail": "Pick a date from today up to 60 days ahead."}


def test_dates_outside_the_window_never_reach_cal(client, cal_slots):
    client.get("/v1/calendar/slots", params={"date": day_in(90)})
    assert cal_slots.call_count == 0


def test_booking_validates_against_the_same_window(cal_bookings):
    for outside in (day_in(-1), day_in(61)):
        result = asyncio.run(calendar_tools.book_slot(outside, "10:00", "asha@example.com", "Asha Rao"))
        assert result.success is False
    assert cal_bookings.call_count == 0
    assert asyncio.run(calendar_tools.book_slot(day_in(61), "10:00", "a@b.co", "A")).error == "date_out_of_window"


def test_an_event_type_id_that_is_not_digits_means_booking_is_unavailable(client, monkeypatch, cal_slots):
    monkeypatch.setattr(settings, "cal_event_type_id", "1/../me")
    assert client.get("/v1/calendar/slots", params={"date": DAY}).status_code == 503
    assert cal_slots.call_count == 0


def test_status_is_cached_for_thirty_seconds(monkeypatch):
    calls = []

    async def build():
        calls.append(1)
        return {"n": len(calls)}

    clock = [100.0]
    monkeypatch.setattr(status_service, "_build_status", build)
    monkeypatch.setattr(status_service, "_status_cache", None)
    monkeypatch.setattr(status_service.time, "monotonic", lambda: clock[0])

    assert asyncio.run(status_service.status()) == {"n": 1}
    clock[0] += 29.9
    assert asyncio.run(status_service.status()) == {"n": 1}
    clock[0] += 0.2
    assert asyncio.run(status_service.status()) == {"n": 2}


def test_lookups_of_one_day_at_the_same_time_make_one_cal_call(cal_slots):
    cal_slots.mock(return_value=httpx.Response(200, json=SLOTS_BODY))

    async def five():
        return await asyncio.gather(*(calendar_tools.check_availability(DAY) for _ in range(5)))

    assert all(r.success for r in asyncio.run(five()))
    assert cal_slots.call_count == 1


def test_a_day_without_slots_offers_the_next_day_that_has_some(cal_slots):
    later, latest = day_in(9), day_in(10)
    both = {"data": {**slots_body(latest, ("04:30",))["data"], **slots_body(later, ("05:00",))["data"]}}
    cal_slots.mock(side_effect=[httpx.Response(200, json={"data": {}}), httpx.Response(200, json=both)])

    result = asyncio.run(calendar_tools.check_availability_from(DAY))

    assert (result.data["date"], result.data["slots"]) == (later, ["10:30"])
    params = cal_slots.calls.last.request.url.params
    assert params["start"].startswith(day_in(8)) and params["end"].startswith(day_in(21))


def test_the_look_ahead_stops_at_the_end_of_the_booking_window(cal_slots):
    cal_slots.mock(return_value=httpx.Response(200, json={"data": {}}))
    result = asyncio.run(calendar_tools.check_availability_from(day_in(60)))
    assert result.success and result.data["slots"] == []
    assert cal_slots.call_count == 1


def test_a_failed_look_ahead_still_says_the_day_is_full(cal_slots):
    cal_slots.mock(side_effect=[httpx.Response(200, json={"data": {}}), httpx.Response(500)])
    result = asyncio.run(calendar_tools.check_availability_from(DAY))
    assert result.success and (result.data["date"], result.data["slots"]) == (DAY, [])


def test_a_day_is_written_the_way_people_say_it():
    assert calendar_tools.spoken_day("2026-12-27") == "Sunday 27 December"
    assert calendar_tools.spoken_day("2027-01-03") == "Sunday 3 January"


def test_the_phone_gets_the_slots_without_the_note_about_the_page():
    result = ToolResult(success=True, data={"date": DAY, "slots": ["10:00"], "count": 1}, message="")
    text = TOOLS["check_availability"].result_text(result, {"date": DAY}, "voice")
    assert text == f"[AVAILABILITY RESULTS for {DAY}]:\n10:00 AM"
