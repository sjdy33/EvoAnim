import base64
import json
import os
from pathlib import Path
import re
from time import perf_counter
from typing import Any, Protocol

from ..agents.chat import ChatEndpoint
from ..config import ROOT, read_json
from ..validator import validate_json_schema
from .media import extract_frames

RUBRIC = "evoanim.evaluation.v1"
WEIGHTS = {"task_completion": 0.25, "motion_readability": 0.20, "temporal_consistency": 0.20,
           "pose_quality": 0.20, "composition": 0.10, "aesthetics": 0.05}


class Evaluator(Protocol):
    source: str

    def evaluate(self, task: str, prompt: str, render: dict[str, Any], objective: dict[str, Any],
                 canvas: dict[str, Any]) -> dict[str, Any]: ...


def finish(result: dict[str, Any], source: str, model: str, started: float, seconds: float) -> dict[str, Any]:
    validate_json_schema("evaluation", result)
    if any(not 0 <= o["time_range"][0] <= o["time_range"][1] <= seconds + 0.001
           for o in result["observations"]):
        raise ValueError("Visual observation time range is outside the clip")
    score = sum(result["scores"][key] * weight for key, weight in WEIGHTS.items())
    return {**result, "overall_score": round(score, 2), "source": source, "rubric_version": RUBRIC,
            "model": model, "inference_ms": round((perf_counter() - started) * 1000)}


class MockEvaluator:
    source = "mock"

    def evaluate(self, task: str, prompt: str, render: dict[str, Any], objective: dict[str, Any],
                 canvas: dict[str, Any]) -> dict[str, Any]:
        started = perf_counter()
        checks = objective["checks"]
        score = lambda *names: max(0, 90 - 32 * sum(not checks[name] for name in names))
        scores = {
            "task_completion": score("task_format", "moves_right", "rider_seated", "feet_on_pedals"),
            "motion_readability": score("moves_right", "wheels_roll", "crank_turns"),
            "temporal_consistency": score("transforms_normal", "feet_on_pedals"),
            "pose_quality": score("rider_seated", "feet_on_pedals"),
            "composition": score("in_frame"), "aesthetics": 85,
        }
        result = {"overall_score": 0, "scores": scores, "hard_constraints": checks,
                  "observations": objective["observations"],
                  "verdict": "accepted" if objective["passed"] else "needs_improvement"}
        return finish(result, self.source, "objective-derived-fixture", started,
                      canvas["duration_frames"] / canvas["fps"])


def encoded_media(path: Path, media_type: str, *, limit_mib: int = 24, raw_base64: bool = False) -> str:
    if path.stat().st_size > limit_mib * 1024 * 1024:
        raise ValueError(f"Media exceeds {limit_mib} MiB inline upload limit")
    payload = base64.b64encode(path.read_bytes()).decode("ascii")
    return payload if raw_base64 else f"data:{media_type};base64,{payload}"


class CloudEvaluator:
    source = "vlm"

    def __init__(self, config: dict[str, Any]):
        self.endpoint = ChatEndpoint(os.getenv("VLM_API_URL") or config["url"],
                                     os.getenv("VLM_MODEL") or config["model"], "VLM_API_KEY",
                                     config["timeout_seconds"])
        self.mode = config["input_mode"]
        self.provider = os.getenv("VLM_PROVIDER") or config.get("provider", "openai")
        self.video_type = config["video_content_type"]
        self.count = int(config["frame_count"])
        self.max_tokens = int(config["max_tokens"])
        if self.mode not in {"images", "video"} or not 2 <= self.count <= 12 or self.video_type != "video_url":
            raise ValueError("Invalid VLM media settings")
        if self.provider not in {"openai", "zhipu"}:
            raise ValueError("Invalid VLM provider")
        if self.provider == "zhipu" and self.mode != "images":
            raise ValueError("Zhipu evaluation of local renders requires images mode")

    def evaluate(self, task: str, prompt: str, render: dict[str, Any], objective: dict[str, Any],
                 canvas: dict[str, Any]) -> dict[str, Any]:
        started = perf_counter()
        zhipu = self.provider == "zhipu"
        glm_53_flash = zhipu and self.endpoint.model.startswith("glm-5.3-flash")
        limit_mib = 5 if zhipu else 24
        raw_base64 = zhipu and not glm_53_flash
        schema = read_json(ROOT / "schemas/evaluation.schema.json")
        content: list[dict[str, Any]] = [{
            "type": "text", "text": json.dumps({"task": task, "canvas": canvas, "objective": objective,
                                                "response_schema": schema}, ensure_ascii=False),
        }]
        sheet = Path(render["contact_sheet"])
        content.append({"type": "text", "text": "Contact sheet in chronological row-major order:"})
        content.append({"type": "image_url", "image_url": {
            "url": encoded_media(sheet, "image/png", limit_mib=limit_mib, raw_base64=raw_base64),
        }})
        video = Path(render["video_path"])
        if self.mode == "video":
            content.append({"type": self.video_type, self.video_type: {"url": encoded_media(video, "video/mp4")}})
        else:
            frames = extract_frames(video, sheet.parent / "frames", self.count, canvas["fps"], canvas["duration_frames"])
            for timestamp, image in frames:
                content.append({"type": "text", "text": f"Frame at {timestamp:.3f} seconds."})
                content.append({"type": "image_url", "image_url": {
                    "url": encoded_media(image, "image/jpeg", limit_mib=limit_mib, raw_base64=raw_base64),
                }})
        options: dict[str, Any] = {"max_tokens": self.max_tokens}
        if glm_53_flash:
            options.update(thinking={"type": "enabled"}, reasoning_effort="low")
        elif zhipu:
            options.update(thinking={"type": "disabled"}, do_sample=False)
        else:
            options.update(response_format={"type": "json_object"}, temperature=0)
        raw = self.endpoint.complete(
            [{"role": "system", "content": prompt}, {"role": "user", "content": content}], **options,
        )
        if zhipu:
            fence = re.fullmatch(r"```(?:json)?\s*\n(.*?)\n\s*```", raw.strip(), re.IGNORECASE | re.DOTALL)
            if fence:
                raw = fence[1]
        return finish(json.loads(raw), self.source, self.endpoint.model, started, canvas["duration_frames"] / canvas["fps"])
