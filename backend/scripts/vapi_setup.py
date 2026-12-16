"""Create or update the Vapi assistant that calls this backend as its custom LLM."""

import os
import sys

import httpx

VAPI_API = "https://api.vapi.ai"
REQUIRED = ("VAPI_API_KEY", "VAPI_SECRET", "PUBLIC_URL")


def assistant_payload(public_url: str, secret: str) -> dict:
    return {
        "name": "Diablo",
        "firstMessage": (
            "Hi, I am Diablo, Raghavendra's assistant. You can ask about his projects, his live coding ratings, "
            "or book a call with him."
        ),
        "endCallMessage": "Thanks for calling. Bye!",
        "endCallPhrases": ["goodbye", "bye bye", "that is all", "end the call"],
        "maxDurationSeconds": 600,
        "silenceTimeoutSeconds": 30,
        "backgroundDenoisingEnabled": True,
        "model": {
            "provider": "custom-llm",
            "url": public_url.rstrip("/"),
            "model": "diablo",
            "headers": {"X-Vapi-Secret": secret},
        },
        "voice": {"provider": "vapi", "voiceId": "Elliot"},
        "transcriber": {"provider": "deepgram", "model": "nova-2", "language": "en"},
        "artifactPlan": {"recordingEnabled": False},
    }


def save_assistant(api_key: str, payload: dict, assistant_id: str | None) -> dict:
    method, path = ("PATCH", f"/assistant/{assistant_id}") if assistant_id else ("POST", "/assistant")
    response = httpx.request(method, VAPI_API + path, json=payload, headers={"Authorization": f"Bearer {api_key}"})
    response.raise_for_status()
    return response.json()


def main() -> None:
    missing = [name for name in REQUIRED if not os.environ.get(name)]
    if missing:
        sys.exit(f"Set these environment variables first: {', '.join(missing)}")
    payload = assistant_payload(os.environ["PUBLIC_URL"], os.environ["VAPI_SECRET"])
    try:
        result = save_assistant(os.environ["VAPI_API_KEY"], payload, os.environ.get("VAPI_ASSISTANT_ID"))
    except httpx.HTTPError as e:
        sys.exit(f"Vapi request failed: {type(e).__name__}")
    print(f"Assistant {result.get('id')} saved. Set VAPI_ASSISTANT_ID to this id to update it next time.")


if __name__ == "__main__":
    main()
