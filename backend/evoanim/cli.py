import argparse
from hashlib import sha256
import json
from pathlib import Path
import os
import re
import sys
from typing import Any
from uuid import uuid4

from .config import ROOT, load_env, read_json, read_yaml
from .evaluator import CloudEvaluator, Evaluator, MockEvaluator, RUBRIC
from .generator import Generator, MockGenerator, QwenGenerator
from .graph import Services, Workflow, execute
from .prompts import read_prompt
from .renderer_client import RemotionRenderer
from .storage import ExperimentStore
from .storage.prompt_registry import PromptRegistry

TRACKS = ("mock", "mock-ab", "qwen-vlm", "qwen-mock", "mock-vlm")


def fingerprint(files: list[Path]) -> str:
    digest = sha256()
    for path in sorted(files):
        digest.update(path.relative_to(ROOT).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def get_settings(args: argparse.Namespace) -> dict[str, Any]:
    settings = read_yaml(ROOT / "configs/evolution.yaml")
    for key in ("baseline_samples", "candidate_samples", "max_rounds"):
        value = getattr(args, key, None)
        if value is not None:
            settings[key] = value
    validate_settings(settings)
    return settings


def validate_settings(settings: dict[str, Any]) -> None:
    base, candidate = settings["baseline_samples"], settings["candidate_samples"]
    repeated = settings["min_repeat_defects"]
    if not 2 <= candidate <= min(5, base) or not 2 <= repeated <= base <= 40:
        raise ValueError("Choose 2–40 baseline samples, 2–5 candidate samples and a feasible repeat threshold")
    required = 2 * (base + candidate)
    if not 1 <= settings["max_rounds"] <= 8 or not required <= settings["max_model_calls"] <= 2000:
        raise ValueError("Invalid campaign round or call budget")
    if any(not 0 <= settings[key] <= 4 for key in ("generation_retries", "render_retries", "evaluation_retries")):
        raise ValueError("Retry limits must be between zero and four")
    if not (0 < settings["minimum_win_rate"] <= 1 and 0 < settings["minimum_score_gain"] <= 100
            and settings["minimum_metric_gain"] > 0):
        raise ValueError("Invalid A/B thresholds")


def run(args: argparse.Namespace) -> dict[str, Any]:
    checkpoint = ROOT / "data/checkpoints.sqlite3"
    runs = ROOT / "runs"
    campaign = args.resume or args.id or f"{args.command}-{uuid4().hex[:12]}"
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,59}", campaign):
        raise ValueError("Campaign ID is invalid")
    if args.resume and args.id:
        raise ValueError("Use --resume with the existing ID")
    model_config = read_yaml(ROOT / "configs/model.yaml")
    render_config = read_yaml(ROOT / "configs/renderer.yaml")
    saved = read_json(runs / campaign / "campaign.json") if args.resume else {}
    settings = saved["settings"] if saved else get_settings(args)
    validate_settings(settings)
    demo = saved["demo"] if saved else args.command == "demo"
    generator_mode = saved.get("generator_mode", args.generator)
    evaluator_mode = saved.get("evaluator_mode", args.evaluator)
    mock_ab = saved.get("mock_ab", getattr(args, "mock_ab", False))
    if mock_ab and (generator_mode != "mock" or evaluator_mode != "mock" or demo):
        raise ValueError("Mock A/B requires the evolve command with both Mock adapters")
    track = "mock-ab" if mock_ab else "mock" if generator_mode == evaluator_mode == "mock" else f"{generator_mode}-{evaluator_mode}"
    seed = saved.get("seed", args.seed if args.seed is not None else render_config["seed"])
    if not 0 <= seed < 2**31 - 1:
        raise ValueError("Seed is out of range")
    task = read_yaml(ROOT / "tasks/pelican_bicycle.yaml")
    frozen = {name: read_prompt(f"{name}.md") for name in ("base_system", "evaluator", "evolver")}
    renderer_version = fingerprint([*(ROOT / "renderer/src").rglob("*.*"), ROOT / "renderer/package-lock.json",
                                    ROOT / "configs/renderer.yaml", ROOT / "schemas/scene.schema.json"])
    harness_version = fingerprint([*(ROOT / "backend/evoanim").rglob("*.py"),
                                   *(ROOT / "schemas").glob("*.json"),
                                   ROOT / "tasks/pelican_bicycle.scene.json"])
    generator: Generator = (MockGenerator(mock_ab) if generator_mode == "mock"
                            else QwenGenerator(model_config["generator"]))
    evaluator: Evaluator = MockEvaluator() if evaluator_mode == "mock" else CloudEvaluator(model_config["evaluator"])
    provenance = {
        "generator_mode": generator_mode, "evaluator_mode": evaluator_mode, "mock_ab": mock_ab, "track": track,
        "renderer_version": renderer_version, "harness_version": harness_version, "rubric_version": RUBRIC,
        "frozen_hashes": {name: sha256(value.encode()).hexdigest() for name, value in frozen.items()},
        "model_config_hash": fingerprint([ROOT / "configs/model.yaml"]),
        "endpoint_identity_hash": sha256(json.dumps([
            os.getenv(name) for name in ("QWEN_MODEL", "QWEN_API_URL", "VLM_MODEL", "VLM_API_URL", "VLM_PROVIDER")
        ]).encode()).hexdigest(),
    }
    if saved and (task != saved["task"] or any(saved.get(key) != value for key, value in provenance.items())):
        raise ValueError("Campaign inputs changed. Restore the original task, software or configuration before resuming.")
    registry = PromptRegistry(ROOT / "data/prompts" / track, read_prompt("animation_skill/v000.md"))
    workflow = Workflow(Services(runs, ExperimentStore(ROOT / "data/experiments.sqlite3"), registry, generator,
                                 evaluator, RemotionRenderer(render_config), task, frozen, settings, provenance, seed, demo))
    return execute(workflow, campaign, checkpoint, bool(args.resume))


def main() -> None:
    load_env()
    parser = argparse.ArgumentParser(prog="evoanim", description="EvoAnim SVG animation and prompt evolution")
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("demo", "evolve"):
        sub = commands.add_parser(command)
        sub.add_argument("--id")
        sub.add_argument("--resume", metavar="CAMPAIGN")
        sub.add_argument("--seed", type=int)
        sub.add_argument("--generator", choices=("mock", "qwen"), default="mock")
        sub.add_argument("--evaluator", choices=("mock", "vlm"), default="mock")
        if command == "evolve":
            sub.add_argument("--mock-ab", action="store_true")
            for option in ("baseline-samples", "candidate-samples", "max-rounds"):
                sub.add_argument("--" + option, type=int)
    prompts = commands.add_parser("prompts")
    prompts.add_argument("--track", choices=TRACKS, default="mock")
    prompts.add_argument("--rollback", metavar="VERSION")
    args = parser.parse_args()
    try:
        if args.command == "prompts":
            registry = PromptRegistry(ROOT / "data/prompts" / args.track, read_prompt("animation_skill/v000.md"))
            if args.rollback:
                registry.rollback(args.rollback)
            result = {"track": args.track, "champion": registry.champion(), "history": registry.history()}
        else:
            result = run(args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if result.get("status") == "ERROR":
            raise SystemExit(1)
    except (ValueError, OSError) as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
