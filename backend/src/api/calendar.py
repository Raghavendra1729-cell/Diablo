from fastapi import APIRouter, HTTPException

from src.tools.calendar_tools import check_availability

router = APIRouter()

_STATUS_BY_ERROR = {"calendar_unavailable": 503, "invalid_date": 400, "date_out_of_window": 400}


async def _slots(date: str) -> list[str]:
    result = await check_availability(date)
    if not result.success:
        raise HTTPException(_STATUS_BY_ERROR.get(result.error, 502), result.message)
    return result.data.get("slots", []) if result.data else []


@router.get("/v1/availability")
async def availability(date: str):
    slots = await _slots(date)
    return {"date": date, "available_slots": slots, "count": len(slots)}


@router.get("/v1/calendar/slots")
async def calendar_slots(date: str):
    return {"slots": await _slots(date)}
