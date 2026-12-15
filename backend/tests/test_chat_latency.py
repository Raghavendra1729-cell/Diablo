"""Regression checks for the web chat request budget."""

import httpx

from tests.conftest import stream_events


def test_stalled_gateway_is_not_retried(client, model):
    model.route.mock(side_effect=httpx.ReadTimeout("stalled"))
    _, events = stream_events(client, "What did he build?")
    assert events[-1][1]["code"] == "model_unavailable"
    assert model.route.call_count == 1
