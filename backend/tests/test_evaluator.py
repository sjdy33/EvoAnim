import math
import base64
import json
from pathlib import Path
from time import perf_counter

import httpx
import pytest

from evoanim.agents.chat import ChatEndpoint
from evoanim.evaluator import CloudEvaluator, MockEvaluator, finish
from evoanim.evaluator.objective import analyze

CANVAS = {"width": 1280, "height": 720, "fps": 24, "duration_frames": 192}


def telemetry(contact=True):
    frames = []
    for i in range(192):
        x = i * 4
        matrix = [1, 0, 0, 1, x, 150]
        bike = {
            "asset_ref": "bicycle.side.v1", "position": [x, 150], "bounds": [x, 150, x + 350, 500],
            "transforms": {"front-wheel": matrix, "rear-wheel": matrix},
            "angles": {"front_wheel": math.degrees(x / 60), "rear_wheel": math.degrees(x / 60), "crank": i * 6},
            "anchors": {"seat": [x + 150, 300], "pedal-right": [x + 200, 500], "pedal-left": [x + 150, 500]},
        }
        rider = {
            "asset_ref": "pelican.side.v1", "bounds": [x, 150, x + 350, 500], "transforms": {"body": matrix},
            "anchors": {"pelvis": [x + 150, 286], "foot-near": [x + 200, 500],
                        "foot-far": [x + 150, 500 if contact else 480]},
        }
        frames.append({"frame": i, "entities": [bike, rider]})
    return {"canvas": CANVAS, "frames": frames}


def test_measured_contact_and_mock_rubric():
    working = analyze(telemetry(), CANVAS)
    flawed = analyze(telemetry(False), CANVAS)
    assert working["passed"] and working["metrics"]["foot_contact_rate"] == 1
    assert not flawed["passed"] and flawed["metrics"]["foot_contact_rate"] == 0
    assert flawed["observations"][0]["code"] == "FOOT_PEDAL_MISMATCH"
    evaluator = MockEvaluator()
    baseline = evaluator.evaluate("", "", {}, flawed, CANVAS)
    candidate = evaluator.evaluate("", "", {}, working, CANVAS)
    assert baseline["source"] == "mock"
    assert candidate["overall_score"] > baseline["overall_score"]


def test_video_adapter_and_rubric_range(monkeypatch, tmp_path: Path):
    objective = analyze(telemetry(False), CANVAS)
    example = MockEvaluator().evaluate("", "", {}, objective, CANVAS)
    envelope = {key: example[key] for key in ("overall_score", "scores", "hard_constraints", "observations", "verdict")}

    def complete(self, messages, **kwargs):
        assert any(item["type"] == "video_url" for item in messages[1]["content"])
        return json.dumps(envelope)

    monkeypatch.setattr(ChatEndpoint, "complete", complete)
    evaluator = CloudEvaluator({"url": "https://example.invalid/v1/chat/completions", "model": "offline-test",
                                "timeout_seconds": 1, "input_mode": "video", "frame_count": 5,
                                "max_tokens": 256, "video_content_type": "video_url"})
    video, sheet = tmp_path / "clip.mp4", tmp_path / "sheet.png"
    for path in video, sheet:
        path.write_bytes(b"test")
    result = evaluator.evaluate("task", "frozen", {"video_path": str(video), "contact_sheet": str(sheet)}, objective, CANVAS)
    assert result["source"] == "vlm"
    envelope["observations"][0]["time_range"] = [1, 10]
    with pytest.raises(ValueError, match="outside"):
        finish(envelope, "test", "test", perf_counter(), 8)


@pytest.mark.parametrize("model", ["glm-4.6v-flash", "glm-5.3-flash"])
def test_zhipu_uses_base64_frames_and_validates_text_json(monkeypatch, tmp_path: Path, model):
    objective = analyze(telemetry(), CANVAS)
    example = MockEvaluator().evaluate("", "", {}, objective, CANVAS)
    envelope = {key: example[key] for key in ("overall_score", "scores", "hard_constraints", "observations", "verdict")}
    sheet, frame = tmp_path / "sheet.png", tmp_path / "frame.jpg"
    sheet.write_bytes(b"sheet")
    frame.write_bytes(b"frame")
    monkeypatch.setattr("evoanim.evaluator.extract_frames", lambda *args: [(2.5, frame)])
    monkeypatch.setenv("VLM_PROVIDER", "zhipu")
    monkeypatch.setenv("VLM_MODEL", model)

    def complete(self, messages, **kwargs):
        assert "response_format" not in kwargs
        content = messages[1]["content"]
        images = [item["image_url"]["url"] for item in content if item["type"] == "image_url"]
        if model == "glm-5.3-flash":
            assert kwargs["thinking"] == {"type": "enabled"}
            assert kwargs["reasoning_effort"] == "low"
            assert images == ["data:image/png;base64,c2hlZXQ=", "data:image/jpeg;base64,ZnJhbWU="]
        else:
            assert kwargs["thinking"] == {"type": "disabled"}
            assert [base64.b64decode(value, validate=True) for value in images] == [b"sheet", b"frame"]
        assert any(item.get("text") == "Frame at 2.500 seconds." for item in content)
        return "```json\n" + json.dumps(envelope) + "\n```"

    monkeypatch.setattr(ChatEndpoint, "complete", complete)
    evaluator = CloudEvaluator({"url": "https://example.invalid/v1/chat/completions", "model": "offline-test",
                                "timeout_seconds": 1, "input_mode": "images", "frame_count": 5,
                                "max_tokens": 256, "video_content_type": "video_url"})
    result = evaluator.evaluate("task", "frozen", {"video_path": "clip.mp4", "contact_sheet": str(sheet)},
                                objective, CANVAS)
    assert result["source"] == "vlm"
    assert result["verdict"] == "accepted"


def test_provider_error_records_code_without_echoing_response_body(monkeypatch):
    transport = httpx.MockTransport(lambda request: httpx.Response(
        429, json={"error": {"code": "1309", "message": "private provider details"}},
    ))
    client = httpx.Client(transport=transport)
    monkeypatch.setattr("evoanim.agents.chat.httpx.Client", lambda **kwargs: client)
    endpoint = ChatEndpoint("https://example.invalid/v1/chat/completions", "test-model", "TEST_API_KEY", 1)
    with pytest.raises(ValueError) as error:
        endpoint.complete([{"role": "user", "content": "test"}])
    assert str(error.value) == "Chat endpoint returned HTTP 429 (provider code 1309)"
