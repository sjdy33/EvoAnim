from functools import lru_cache
import json
from typing import Any

from jsonschema import Draft202012Validator

from .config import ROOT, read_json
from .models import Anchor, Attach, Keyframe, PedalCycle, PedalIK, Pin, PoseCycle, RollWithTranslation, Scene, TwoBoneIK


@lru_cache
def asset_manifest() -> dict[str, Any]:
    assets = {}
    for path in sorted((ROOT / "assets").glob("**/manifest.json")):
        manifest = read_json(path)
        assets[manifest["asset_id"]] = manifest
    return assets


@lru_cache
def schema_validator(name: str) -> Draft202012Validator:
    schema = read_json(ROOT / f"schemas/{name}.schema.json")
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def validate_json_schema(name: str, value: Any) -> None:
    errors = list(schema_validator(name).iter_errors(value))
    if errors:
        detail = json.dumps([{"path": e.json_path, "error": e.message[:700]} for e in errors[:4]], ensure_ascii=False)
        raise ValueError(f"{name} JSON schema: {detail}")


def validate_scene(value: Any) -> Scene:
    validate_json_schema("scene", value)
    # JSON Schema treats 192.0 as an integer. Both runtimes accept it as a JSON number.
    scene = Scene.model_validate(_normalize_integers(value))
    check_references(scene)
    return scene


def _normalize_integers(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _normalize_integers(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_normalize_integers(item) for item in value]
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def check_references(scene: Scene) -> None:
    entities = {entity.id: entity for entity in scene.entities}
    if len(entities) != len(scene.entities):
        raise ValueError("Duplicate entity")
    assets = asset_manifest()

    def asset(entity_id: str) -> dict[str, Any]:
        if entity_id not in entities:
            raise ValueError(f"Unknown entity: {entity_id}")
        asset_id = entities[entity_id].asset_ref
        if asset_id not in assets:
            raise ValueError(f"Unknown asset: {asset_id}")
        return assets[asset_id]

    def anchor(ref: Anchor) -> None:
        if ref.anchor not in asset(ref.entity)["anchors"]:
            raise ValueError(f"Unknown anchor: {ref.anchor}")

    placements: dict[str, str | None] = {}
    ik: set[tuple[str, str]] = set()
    for rule in scene.constraints:
        if isinstance(rule, (Attach, Pin)):
            anchor(rule.source)
            if rule.source.entity in placements:
                raise ValueError(f"Multiple placements for {rule.source.entity}")
            if isinstance(rule, Attach):
                anchor(rule.destination)
                placements[rule.source.entity] = rule.destination.entity
            else:
                placements[rule.source.entity] = None
            continue
        if asset(rule.rider)["asset_id"] != "pelican.side.v1":
            raise ValueError("IK needs a pelican")
        sides: tuple[str, ...]
        if isinstance(rule, TwoBoneIK):
            anchor(rule.destination)
            sides = (rule.side,)
        else:
            if asset(rule.bicycle)["asset_id"] != "bicycle.side.v1":
                raise ValueError("Pedal IK needs a bicycle")
            sides = ("near", "far")
        for side in sides:
            leg = (rule.rider, side)
            if leg in ik:
                raise ValueError(f"Multiple IK constraints for {leg}")
            ik.add(leg)
    for entity in placements:
        visited: set[str] = set()
        here: str | None = entity
        while here is not None and here in placements:
            if here in visited:
                raise ValueError(f"Cyclic attachment: {here}")
            visited.add(here)
            here = placements[here]

    for motion in scene.motions:
        manifest = asset(motion.target.entity)
        part = motion.target.part
        if part and part not in manifest["parts"]:
            raise ValueError(f"Unknown part: {part}")
        if motion.end >= scene.canvas.duration_frames:
            raise ValueError("Motion extends beyond the scene")
        if isinstance(motion, RollWithTranslation) and (
            part not in {"front-wheel", "rear-wheel"} or manifest["asset_id"] != "bicycle.side.v1"
            or motion.target.entity in placements
        ):
            raise ValueError("Wheel roll requires a wheel on a freely moving bicycle")
        if isinstance(motion, PedalCycle) and (part != "crank" or manifest["asset_id"] != "bicycle.side.v1"):
            raise ValueError("Pedal cycle requires the bicycle crank")
        if isinstance(motion, (PoseCycle, Keyframe)):
            keys = [key.frame for key in motion.keys]
            first, last = (0, motion.period) if isinstance(motion, PoseCycle) else (motion.start, motion.end)
            if keys[0] != first or keys[-1] != last or keys != sorted(set(keys)):
                raise ValueError("Keys must increase and span the animation")
            if isinstance(motion, PoseCycle) and motion.keys[0].value != motion.keys[-1].value:
                raise ValueError("Pose cycle must end at its starting angle")
            if isinstance(motion, Keyframe) and motion.channel == "scale" and any(
                not 0.05 <= key.value <= 5 for key in motion.keys
            ):
                raise ValueError("Invalid scale key value")


def parse_scene(text: str) -> Scene:
    if len(text) > 240_000:
        raise ValueError("Scene response exceeds size limit")
    return validate_scene(json.loads(text))
