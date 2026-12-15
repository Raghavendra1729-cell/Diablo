from datetime import timedelta

from src.tools.calendar_tools import today_ist


def day_in(days: int) -> str:
    return (today_ist() + timedelta(days=days)).isoformat()


DAY = day_in(7)


def slots_body(day: str, utc_times: tuple[str, ...]) -> dict:
    return {"data": {day: [{"start": f"{day}T{t}:00.000Z"} for t in utc_times]}}
