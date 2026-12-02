from dataclasses import asdict, dataclass
import json
import os
from time import perf_counter
from typing import Any, Protocol

from ..agents.chat import ChatEndpoint
from ..config import ROOT, read_json
from ..validator import asset_manifest


SCENE_FORMAT = """Write a runnable scene instance with these fields:
- version: "evoanim.scene.v1".
- canvas: width, height, fps, duration_frames (seconds times fps), background.
- entities: id, asset_ref, transform (x, y, rotation, scale), z_index.
- constraints: attach has source and destination anchor objects {entity, anchor}
  and an optional [x,y] offset in world pixels. pedal_ik has rider and bicycle entity IDs.
  An attach or pin places the entire source entity. Allow at most one attach or pin per source entity.
  For a cyclist, use one pelvis-to-seat attach and one pedal_ik. Pedal IK places both feet; no extra pins.
  For other scenes, pin uses source and point, and two_bone_ik uses rider, side, and destination.
- motions: each has type, target {entity, part?}, start, end (last frame is duration_frames minus 1).
  Translate uses from/to [x,y] points. Wheel roll uses radius. Pedal cycle uses period in frames.
  Whole-entity travel targets {"entity":"bike"} (substitute the bicycle's ID). Omit part on travel
  so that the frame, wheels and seat move together. Set part on wheel roll and crank rotation.
  Oscillate uses channel, amplitude, period and optional phase in degrees. Rotate and scale use scalar from/to.
  Follow_path uses points, keyframe uses channel and keys, pose_cycle uses period and keys.
- camera: x, y, zoom. Empty object means the default camera.
Use entity IDs for links between entities and exact catalog names for parts and anchors."""


@dataclass(frozen=True)
class Generation:
    source: str
    raw: str
    inference_ms: int
    model: str

    def record(self) -> dict[str, Any]:
        return asdict(self)


class Generator(Protocol):
    source: str

    def generate(self, task: str, base: str, skill: str, seed: int, repair: str = "") -> Generation: ...


def rig_catalog() -> dict[str, Any]:
    return {
        asset_id: {
            "parts": list(item["parts"]),
            "anchors": {name: anchor["point"] for name, anchor in item["anchors"].items()},
        }
        for asset_id, item in asset_manifest().items()
    }


class QwenGenerator:
    source = "qwen"

    def __init__(self, config: dict[str, Any]):
        self.endpoint = ChatEndpoint(os.getenv("QWEN_API_URL") or config["url"],
                                     os.getenv("QWEN_MODEL") or config["model"], "QWEN_API_KEY",
                                     config["timeout_seconds"])
        self.context_length = int(config["context_length"])
        self.max_tokens = int(config["max_tokens"])
        if not 256 <= self.max_tokens < self.context_length:
            raise ValueError("Qwen max_tokens must fit within context_length")
        self.temperature = float(config["temperature"])

    def generate(self, task: str, base: str, skill: str, seed: int, repair: str = "") -> Generation:
        schema = read_json(ROOT / "schemas/scene.schema.json")
        compact = lambda value: json.dumps(value, separators=(",", ":"), ensure_ascii=False)
        messages = [
            {"role": "system", "content": f"{base}\n\n{skill}"},
            {"role": "user", "content": f"Task:\n{task}\n\n{SCENE_FORMAT}\n\n"
             f"Asset catalog:\n{compact(rig_catalog())}\n\n{repair}\n\n"
             "Return the final runnable scene instance as a single JSON object."},
        ]
        start = perf_counter()
        raw = self.endpoint.complete(messages, response_format={"type": "json_object", "schema": schema}, seed=seed,
                                     temperature=self.temperature, max_tokens=self.max_tokens,
                                     chat_template_kwargs={"enable_thinking": False})
        return Generation(self.source, raw, round(1000 * (perf_counter() - start)), self.endpoint.model)


class MockGenerator:
    source = "mock"

    def __init__(self, simulate_defect: bool = False):
        self.simulate_defect = simulate_defect

    def generate(self, task: str, base: str, skill: str, seed: int, repair: str = "") -> Generation:
        start = perf_counter()
        scene = read_json(ROOT / "tasks/pelican_bicycle.scene.json")
        for motion in scene["motions"]:
            if motion["type"] == "pedal_cycle":
                motion["phase"] = seed % 360
        if self.simulate_defect and "verifiable foot-to-pedal constraint" not in skill:
            scene["constraints"] = [rule for rule in scene["constraints"] if rule["type"] != "pedal_ik"]
        return Generation(self.source, json.dumps(scene), round(1000 * (perf_counter() - start)), "fixture-v1")
