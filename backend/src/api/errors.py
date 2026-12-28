from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from src.llm.llm_client import ModelBusy, ModelUnavailable, RateLimited
from src.services.match_service import MatchFailed

MODEL_UNAVAILABLE = "The model server is down right now, so I cannot answer. Please try again later."
INTERNAL_ERROR = "An internal error occurred. Please try again."
MATCH_ERRORS = {
    "timeout": "This took too long, so it was stopped. Please try again.",
    "bad_reply": "The model did not give a result that can be used. Please try again.",
    "search_unavailable": "His files cannot be searched right now, so nothing was checked. Please try again later.",
}
SPOKEN_UNAVAILABLE = "I am sorry, I cannot answer right now. Please try again later."
SPOKEN_SLOW = "Sorry, that is taking too long. Could you ask me again?"
SPOKEN_REPEAT = "I didn't catch that. Could you say it again?"
SPOKEN_GREETING = "Hello! How can I help you?"
SPOKEN_TROUBLE = "I'm having trouble connecting to my brain right now."


def _wait(seconds: int) -> str:
    if seconds > 7200:
        return f"about {round(seconds / 3600)} hours"
    if seconds > 120:
        return f"about {round(seconds / 60)} minutes"
    return f"{seconds} seconds"


def rate_limit_message(retry_after: int, reason: str = "rate_limit_exceeded") -> str:
    if reason == "budget_exceeded":
        return f"Diablo has used up its model budget for today. Try again in {_wait(retry_after)}."
    who = "You are sending messages too fast." if reason == "user_rate_limit_exceeded" else "Too many requests."
    return f"{who} Try again in {_wait(retry_after)}."


def spoken_rate_limit(retry_after: int, reason: str = "rate_limit_exceeded") -> str:
    if reason == "budget_exceeded":
        return f"My daily budget is used up, please try again in {_wait(retry_after)}."
    return f"I am getting too many requests, please try again in {_wait(retry_after)}."


def model_busy_message(retry_after: int) -> str:
    return f"The model is busy with other visitors right now. Try again in about {retry_after} seconds."


def spoken_busy(retry_after: int) -> str:
    return f"I am busy with other callers, please try again in about {retry_after} seconds."


def spoken_error(error: Exception) -> str:
    if isinstance(error, RateLimited):
        return spoken_rate_limit(error.retry_after, error.reason)
    if isinstance(error, ModelBusy):
        return spoken_busy(error.retry_after)
    if isinstance(error, ModelUnavailable):
        return SPOKEN_UNAVAILABLE
    return SPOKEN_TROUBLE


def error_code(error: Exception) -> str:
    if isinstance(error, RateLimited):
        return "rate_limited"
    if isinstance(error, ModelBusy):
        return "model_busy"
    if isinstance(error, ModelUnavailable):
        return "model_unavailable"
    if isinstance(error, MatchFailed):
        return error.code
    return "internal"


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    detail = [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
    return JSONResponse({"detail": detail}, status_code=422)
