"""Gemini on Argo: tool-bearing turns must not stream (fork-local workaround).

Argo's streaming adapter puts every parallel Gemini tool call at ``index`` 0 and sends the
``id``/``name`` only for the first, so the stream cannot be reassembled (later names are
never on the wire). The captured fixtures below are real Argo responses to the SAME
request (two parallel tools), streamed vs. not.
"""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent.chat_completion_helpers_tool_calls import _ToolCallAccumulator
from agent.turn_api_call import _should_stream
from providers.base import ProviderProfile

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "argo"
ARGO = "https://apps-stage.inside.anl.gov/argoapi/v1"
TOOLS = [{"type": "function", "function": {"name": "get_weather", "parameters": {}}}]


def _ns(obj):
    if isinstance(obj, dict):
        return SimpleNamespace(**{k: _ns(v) for k, v in obj.items()})
    if isinstance(obj, list):
        return [_ns(v) for v in obj]
    return obj


def test_captured_argo_stream_is_unrecoverable_but_nonstream_is_correct():
    acc = _ToolCallAccumulator()
    for line in (FIXTURES / "gemini_parallel_tools_stream.sse").read_text().splitlines():
        if not line.startswith("data:") or "[DONE]" in line:
            continue
        for choice in json.loads(line[5:]).get("choices", []):
            for tc in choice.get("delta", {}).get("tool_calls") or []:
                acc.feed(_ns(tc))
    streamed = acc.materialize()
    # The upstream defect: two calls collapse into one slot with concatenated args, and
    # the second call's name (get_time) never appears anywhere in the stream.
    assert len(streamed) == 1
    assert streamed[0]["function"]["name"] == "get_weather"
    with pytest.raises(json.JSONDecodeError):
        json.loads(streamed[0]["function"]["arguments"])

    msg = json.loads((FIXTURES / "gemini_parallel_tools_nonstream.json").read_text())["choices"][0]["message"]
    calls = msg["tool_calls"]
    assert [c["function"]["name"] for c in calls] == ["get_weather", "get_time"]
    assert len({c["id"] for c in calls}) == 2
    assert [json.loads(c["function"]["arguments"]) for c in calls] == [{"city": "Paris"}, {"city": "Tokyo"}]


@pytest.mark.parametrize("model,base_url,tools,expected", [
    ("Gemini 4 Hydrogen", ARGO, TOOLS, False),
    ("Gemini 3.8 Flash", ARGO + "/", TOOLS, False),
    ("gemini-4-argon", "https://apps.inside.anl.gov/argoapi/v1", TOOLS, False),
    ("Gemini 4 Hydrogen", ARGO, [], True),          # plain chat keeps streaming
    ("Gemini 4 Hydrogen", ARGO, None, True),
    ("Claude Opus 5.5", ARGO, TOOLS, True),         # Claude on Argo must keep streaming
    ("GPT-5.6 Terra", ARGO, TOOLS, True),
    ("gemini-3-pro", "https://generativelanguage.googleapis.com/v1beta/openai", TOOLS, True),
    ("Gemini 4 Hydrogen", "https://evil.example/inside.anl.gov/argoapi/v1", TOOLS, True),
    ("Gemini 4 Hydrogen", "https://inside.anl.gov.evil.example/argoapi/v1", TOOLS, True),
    ("Gemini 4 Hydrogen", "https://other.inside.anl.gov/v1", TOOLS, True),
])
def test_should_stream_argo_gemini_tool_turns(monkeypatch, model, base_url, tools, expected):
    profile = ProviderProfile(name="custom", auth_type="api_key")
    monkeypatch.setattr("providers.get_provider_profile", lambda name: profile)
    agent = SimpleNamespace(
        provider="custom", model=model, base_url=base_url, tools=tools,
        _disable_streaming=False, _has_stream_consumers=lambda: True,
    )
    assert _should_stream(agent) is expected
