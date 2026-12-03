"""Request shape of the open-model call that drives sop-video-skill (fake transport, no network)."""
import base64
import json

import httpx
import pytest

from app.config import settings
from app.services import gemini_service, sop_skill_service as skill

JPEG = base64.standard_b64encode(b"\xff\xd8\xff fake").decode("ascii")
PNG = base64.standard_b64encode(b"\x89PNG\r\n\x1a\n fake").decode("ascii")


def image(data):
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}}


def reply(finish="stop", text='{"action": "final"}'):
    return {"choices": [{"finish_reason": finish, "message": {"content": text}}],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 50,
                      "prompt_tokens_details": {"cached_tokens": 800}}}


@pytest.fixture
def serve(monkeypatch):
    """serve((status, body), ...) answers the requests in order; returns the list of requests seen."""
    real = httpx.AsyncClient

    def start(*answers):
        seen, queue = [], list(answers)

        def handler(request):
            seen.append(request)
            status, body = queue.pop(0)
            return httpx.Response(status, json=body)

        monkeypatch.setattr(skill.httpx, "AsyncClient",
                            lambda **kwargs: real(transport=httpx.MockTransport(handler), **kwargs))
        return seen

    async def no_sleep(_):
        pass

    monkeypatch.setattr(skill, "_google_token", lambda: "TOKEN")
    monkeypatch.setattr(skill.asyncio, "sleep", no_sleep)
    monkeypatch.setattr(settings, "GCP_PROJECT_ID", "proj")
    return start


def test_open_provider_switches_call_and_name(monkeypatch):
    monkeypatch.setattr(settings, "SOP_SKILL_PROVIDER", "open")
    assert skill.default_model_call() is skill.open_call
    assert skill.model_name() == settings.SOP_SKILL_OPEN_MODEL


async def test_open_call_request_and_reply(serve):
    seen = serve((200, reply()))
    content = [{"type": "text", "text": "圖 P1"}, {**image(JPEG), "cache_control": {"type": "ephemeral"}}, image(PNG)]
    result = await skill.open_call("SYSTEM", content)

    assert (result.text, result.stop_reason) == ('{"action": "final"}', "end_turn")
    assert (result.input_tokens, result.cached_input_tokens, result.output_tokens) == (1000, 800, 50)
    (request,) = seen
    assert "/projects/proj/locations/global/endpoints/openapi/" in str(request.url)
    assert request.headers["authorization"] == "Bearer TOKEN"
    body = json.loads(request.content)
    assert body["model"] == settings.SOP_SKILL_OPEN_MODEL
    assert body["reasoning_effort"] == settings.SOP_SKILL_OPEN_REASONING_EFFORT == "high"
    assert body["messages"][0] == {"role": "system", "content": "SYSTEM"}
    assert body["messages"][1]["content"] == [
        {"type": "text", "text": "圖 P1"},
        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{JPEG}"}},
        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{PNG}"}},
    ]


@pytest.mark.parametrize("finish, stop_reason", [("length", "max_tokens"), ("content_filter", "refusal")])
async def test_open_call_stop_reasons(serve, finish, stop_reason):
    serve((200, reply(finish, None)))
    result = await skill.open_call("S", [{"type": "text", "text": "x"}])
    assert (result.text, result.stop_reason) == ("", stop_reason)


async def test_open_call_retries_429(serve):
    seen = serve((429, {}), (503, {}), (200, reply()))
    assert (await skill.open_call("S", [{"type": "text", "text": "x"}])).text
    assert len(seen) == 3


async def test_open_call_errors(serve, monkeypatch):
    seen = serve((400, {"error": "bad"}))
    with pytest.raises(skill.OpenModelError) as bad:
        await skill.open_call("S", [{"type": "text", "text": "x"}])
    assert len(seen) == 1 and not gemini_service._is_transient_model_error(bad.value)

    monkeypatch.setattr(settings, "GEMINI_RETRY_ATTEMPTS", 2)
    serve((429, {}), (429, {}))
    with pytest.raises(skill.OpenModelError) as busy:
        await skill.open_call("S", [{"type": "text", "text": "x"}])
    assert gemini_service._is_transient_model_error(busy.value)


async def test_clip_becomes_timed_frames(serve, tmp_path):
    import cv2
    import numpy as np
    path = tmp_path / "clip.mp4"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 30, (1280, 720))
    for _ in range(90):  # 3 s
        writer.write(np.full((720, 1280, 3), 90, np.uint8))
    writer.release()

    seen = serve((200, reply()))
    await skill.open_call("S", [{"type": "video", "path": str(path), "fps": 2}])
    parts = json.loads(seen[0].content)["messages"][1]["content"]
    assert "沒有聲音" in parts[0]["text"]
    assert [p["text"] for p in parts[1:] if p["type"] == "text"] == [f"片段內 {t:.1f} s" for t in (0, .5, 1, 1.5, 2, 2.5)]
    images = [p["image_url"]["url"] for p in parts if p["type"] == "image_url"]
    assert len(images) == 6
    data = np.frombuffer(base64.b64decode(images[0].split(",")[1]), np.uint8)
    assert cv2.imdecode(data, 1).shape == (432, 768, 3)


def test_grading_model_follows_open_only(monkeypatch):
    for provider, call, name in (("gemini", skill.gemini_call, settings.SOP_SKILL_GEMINI_MODEL),
                                 ("claude", skill.gemini_call, settings.SOP_SKILL_GEMINI_MODEL),
                                 ("open", skill.open_call, settings.SOP_SKILL_OPEN_MODEL)):
        monkeypatch.setattr(settings, "SOP_SKILL_PROVIDER", provider)
        assert skill.grading_model_call() is call
        assert skill.grading_model_name() == name


def test_split_range_row_needs_no_delete_line():
    draft = skill.load_skill_module("draft")
    old = "20 | 268-340 | a\n21-24 | 340-420 | b"
    split = "20 | 268-325 | a\n21 | 1 | x\n22 | 2 | x\n23 | 3 | x\n24 | 4 | x"
    assert draft.missing_rows(old, split) == []
    assert draft.merge(old, split) == split
    partly = split.rsplit("\n", 1)[0]  # no row for 24
    assert draft.missing_rows(old, partly) == ["21-24"]
    assert "21-24 | 340-420 | b" in draft.merge(old, partly)
