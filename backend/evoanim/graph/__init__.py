from dataclasses import dataclass
import json
from pathlib import Path
import sqlite3
import subprocess
from typing import Any, Callable, Protocol, TypedDict

import httpx
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from ..config import read_json
from ..evaluator import Evaluator
from ..evaluator.objective import analyze
from ..evolver import analyze_failures, compare, propose_patch
from ..generator import Generator
from ..storage import ExperimentStore, write_json, write_text
from ..storage.prompt_registry import PromptRegistry
from ..validator import parse_scene


class Renderer(Protocol):
    def render(self, scene: Path, run_id: str, folder: Path, seed: int) -> dict[str, Any]: ...


class CampaignState(TypedDict, total=False):
    campaign: str
    round: int
    baseline_version: str
    candidate_version: str
    variant: str
    sample: int
    seed: int
    run_id: str
    attempts: dict[str, int]
    error: str
    failed_stage: str
    retry: str
    generated: dict[str, Any]
    scene: dict[str, Any]
    render_result: dict[str, Any]
    objective: dict[str, Any]
    evaluation: dict[str, Any]
    baseline: list[dict[str, Any]]
    candidates: list[dict[str, Any]]
    findings: list[dict[str, Any]]
    patch: dict[str, Any] | None
    comparison: dict[str, Any]
    result: str
    history: list[dict[str, Any]]
    episode_count: int


@dataclass(frozen=True)
class Services:
    runs: Path
    store: ExperimentStore
    registry: PromptRegistry
    generator: Generator
    evaluator: Evaluator
    renderer: Renderer
    task: dict[str, Any]
    frozen: dict[str, str]
    settings: dict[str, Any]
    provenance: dict[str, Any]
    seed: int
    demo: bool = False


class Workflow:
    def __init__(self, service: Services):
        self.service = service

    def folder(self, state: CampaignState) -> Path:
        return self.service.runs / state["campaign"]

    def episode(self, state: CampaignState) -> Path:
        return self.folder(state) / state["run_id"]

    def prompt_version(self, state: CampaignState) -> str:
        return state["baseline_version"] if state["variant"] == "baseline" else state["candidate_version"]

    def model_request(self, state: CampaignState, stage: str,
                      execute: Callable[[], dict[str, Any]]) -> dict[str, Any]:
        attempt = state["attempts"].get(stage, 0)
        path = self.episode(state) / f"{stage}-{attempt:02d}.json"
        if path.exists():
            return read_json(path)
        self.service.store.reserve_call(state["campaign"], f"{state['run_id']}/{stage}/{attempt}",
                                        self.service.settings["max_model_calls"])
        result = execute()
        write_json(path, result)
        return result

    def load_campaign(self, state: CampaignState) -> CampaignState:
        path = self.folder(state)
        metadata = {"campaign": state["campaign"], "task": self.service.task, "settings": self.service.settings,
                    "seed": self.service.seed, "demo": self.service.demo, **self.service.provenance}
        write_json(path / "campaign.json", metadata)
        for name, prompt in self.service.frozen.items():
            write_text(path / "frozen" / (name + ".md"), prompt)
        self.service.store.save_campaign(state["campaign"], {**metadata, "status": "running"})
        return {"round": 1, "baseline_version": self.service.registry.champion(), "variant": "baseline",
                "sample": 0, "baseline": [], "candidates": [], "history": [], "episode_count": 0}

    def prepare_episode(self, state: CampaignState) -> CampaignState:
        version = self.prompt_version(state)
        variant = state["variant"]
        index, round_number = state["sample"], state["round"]
        run_id = f"{state['campaign']}-r{round_number:02d}-{variant[0]}{index + 1:02d}"
        seed = (self.service.seed + 1000 * (round_number - 1) + index) % (2**31 - 1)
        path = self.episode({**state, "run_id": run_id})
        # Snapshots are local to each episode and remain inspectable after rollback.
        write_text(path / "skill_prompt.md", self.service.registry.get(version))
        write_json(path / "task.json", self.service.task)
        write_json(path / "episode_input.json", {"run_id": run_id, "seed": seed,
                   "prompt_version": version, "variant": variant, **self.service.provenance})
        return {"run_id": run_id, "seed": seed, "attempts": {}, "error": "", "failed_stage": "", "retry": "",
                "generated": {}, "scene": {}, "render_result": {}, "objective": {}, "evaluation": {}}

    def generate(self, state: CampaignState, repair: str = "") -> CampaignState:
        try:
            generated = self.model_request(state, "generation", lambda: self.service.generator.generate(
                self.service.task["description"], self.service.frozen["base_system"],
                (self.episode(state) / "skill_prompt.md").read_text(encoding="utf-8"), state["seed"], repair
            ).record())
            return {"generated": generated, "error": "", "failed_stage": ""}
        except (ValueError, httpx.HTTPError) as error:
            return self.failure("generation", error)

    def repair(self, state: CampaignState) -> CampaignState:
        details = state["error"][:1200]
        draft = state.get("generated", {}).get("raw", "")[:7500]
        instruction = ("Fix the previous output using the validation diagnostics. Return the full corrected JSON."
                       f"\nDiagnostics: {details}\nPrevious output: {draft}")
        return self.generate(state, instruction)

    def validate(self, state: CampaignState) -> CampaignState:
        try:
            scene = parse_scene(state["generated"]["raw"]).dsl()
            write_json(self.episode(state) / "scene.json", scene)
            return {"scene": scene, "error": "", "failed_stage": ""}
        except ValueError as error:
            return self.failure("generation", error)

    def render(self, state: CampaignState) -> CampaignState:
        try:
            path = self.episode(state)
            receipt = path / "render.json"
            result = read_json(receipt) if receipt.exists() else None
            if result is None or not all(Path(result[key]).exists()
                                         for key in ("video_path", "contact_sheet", "telemetry_path")):
                result = self.service.renderer.render(path / "scene.json", state["run_id"], path, state["seed"])
                write_json(receipt, result)
            return {"render_result": result, "error": "", "failed_stage": ""}
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            return self.failure("render", error)

    def objective_check(self, state: CampaignState) -> CampaignState:
        try:
            objective = analyze(read_json(Path(state["render_result"]["telemetry_path"])), self.service.task["canvas"])
            write_json(self.episode(state) / "objective_report.json", objective)
            return {"objective": objective, "error": "", "failed_stage": ""}
        except (OSError, ValueError, KeyError, TypeError) as error:
            return self.failure("objective", error)

    def vlm_evaluate(self, state: CampaignState) -> CampaignState:
        try:
            evaluation = self.model_request(state, "evaluation", lambda: self.service.evaluator.evaluate(
                self.service.task["description"], self.service.frozen["evaluator"], state["render_result"],
                state["objective"], state["scene"]["canvas"]
            ))
            write_json(self.episode(state) / "evaluation.json", evaluation)
            return {"evaluation": evaluation, "error": "", "failed_stage": ""}
        except (ValueError, OSError, httpx.HTTPError, subprocess.SubprocessError) as error:
            return self.failure("evaluation", error)

    @staticmethod
    def failure(stage: str, error: Exception) -> CampaignState:
        message = type(error).__name__ if isinstance(error, httpx.HTTPError) else str(error)
        return {"error": message[:2400], "failed_stage": stage}

    def record_failure(self, state: CampaignState) -> CampaignState:
        stage = state["failed_stage"]
        attempt = state["attempts"].get(stage, 0)
        record = {"stage": stage, "attempt": attempt, "error": state["error"]}
        write_json(self.episode(state) / f"failure-{stage}-{attempt:02d}.json", record)
        limit = self.service.settings.get(f"{stage}_retries", 0)
        attempts = {**state["attempts"], stage: attempt + 1}
        destinations = {"generation": "repair", "render": "render", "evaluation": "vlm_evaluate"}
        retry = destinations[stage] if attempt < limit and "budget exhausted" not in state["error"] else "save_episode"
        return {"attempts": attempts, "retry": retry}

    def save_episode(self, state: CampaignState) -> CampaignState:
        row = {
            "status": "failed" if state["error"] else "completed", "run_id": state["run_id"],
            "campaign": state["campaign"], "round": state["round"], "variant": state["variant"], "seed": state["seed"],
            "task_id": self.service.task["id"], "prompt_version": self.prompt_version(state), "error": state["error"],
            "generation": {key: value for key, value in state["generated"].items() if key != "raw"},
            "scene": state["scene"], "render": state["render_result"], "objective": state["objective"],
            "evaluation": state["evaluation"], **self.service.provenance,
        }
        write_json(self.episode(state) / "episode.json", row)
        self.service.store.save_episode(state["run_id"], state["campaign"], row)
        if state["variant"] == "baseline":
            return {"baseline": state["baseline"] + [row], "sample": state["sample"] + 1,
                    "episode_count": state["episode_count"] + 1}
        return {"candidates": state["candidates"] + [row], "sample": state["sample"] + 1,
                "episode_count": state["episode_count"] + 1}

    def next_sample(self, state: CampaignState) -> str:
        if self.service.demo:
            return "finish"
        if state["variant"] == "baseline":
            return "prepare_episode" if state["sample"] < self.service.settings["baseline_samples"] else "collect_episodes"
        return "prepare_episode" if state["sample"] < self.service.settings["candidate_samples"] else "compare"

    def round_path(self, state: CampaignState) -> Path:
        return self.folder(state) / f"round-{state['round']:02d}"

    def collect_episodes(self, state: CampaignState) -> CampaignState:
        write_json(self.round_path(state) / "baseline.json", state["baseline"])
        return {}

    def analyze_failures(self, state: CampaignState) -> CampaignState:
        findings = analyze_failures(state["baseline"], self.service.settings["min_repeat_defects"],
                                    self.service.registry.get(state["baseline_version"]))
        write_json(self.round_path(state) / "findings.json", findings)
        return {"findings": findings}

    def propose_patch(self, state: CampaignState) -> CampaignState:
        patch = propose_patch(state["findings"])
        if patch is None:
            return {"patch": None, "result": "NO_CHANGE"}
        write_json(self.round_path(state) / "patch.json", patch)
        return {"patch": patch}

    def build_candidate(self, state: CampaignState) -> CampaignState:
        patch = state["patch"]
        assert patch is not None
        try:
            version = self.service.registry.create_candidate(
                state["baseline_version"], patch, f"{state['campaign']}/round-{state['round']}"
            )
        except ValueError as error:
            write_json(self.round_path(state) / "patch_rejected.json", {"reason": str(error)})
            return {"candidate_version": "", "result": "NO_CHANGE"}
        return {"candidate_version": version, "variant": "candidate", "sample": 0, "candidates": []}

    def compare(self, state: CampaignState) -> CampaignState:
        patch = state["patch"]
        assert patch is not None
        result = compare(state["baseline"], state["candidates"], patch, self.service.settings)
        write_json(self.round_path(state) / "comparison.json", result)
        return {"comparison": result}

    def decide(self, state: CampaignState, promote: bool) -> CampaignState:
        version, reason = state["candidate_version"], state["comparison"]["reason"]
        accepted = self.service.registry.decide(version, promote, reason)
        result = "PROMOTED" if accepted else "ROLLED_BACK"
        record = {"round": state["round"], "baseline": state["baseline_version"], "candidate": version,
                  "accepted": accepted, "reason": reason if accepted or not promote else "Concurrent champion change"}
        write_json(self.round_path(state) / "decision.json", record)
        return {"result": result, "history": state["history"] + [record]}

    def next_round(self, state: CampaignState) -> CampaignState:
        return {"round": state["round"] + 1, "baseline_version": self.service.registry.champion(),
                "candidate_version": "", "variant": "baseline", "sample": 0, "baseline": [], "candidates": [],
                "findings": [], "patch": None, "comparison": {}}

    def finish(self, state: CampaignState) -> CampaignState:
        demo_row = state["baseline"][0] if self.service.demo else None
        result = state.get("result", "ERROR")
        if demo_row is not None:
            result = "DEMO" if demo_row["status"] == "completed" and demo_row["objective"]["passed"] else "ERROR"
        elif result == "NO_CHANGE" and not any(row["status"] == "completed" for row in state["baseline"]):
            result = "ERROR"
        report = {"campaign": state["campaign"], "status": result, "champion": self.service.registry.champion(),
                  "rounds": state["round"], "episode_count": state["episode_count"], "history": state["history"],
                  "demo_episode": demo_row, **self.service.provenance}
        write_json(self.folder(state) / "summary.json", report)
        self.service.store.save_campaign(state["campaign"], report)
        return {"result": result}

    def graph(self, saver: SqliteSaver):
        graph = StateGraph(CampaignState)
        graph.add_node("load_campaign", self.load_campaign)
        graph.add_node("prepare_episode", self.prepare_episode)
        graph.add_node("generate", self.generate)
        graph.add_node("validate", self.validate)
        graph.add_node("repair", self.repair)
        graph.add_node("render", self.render)
        graph.add_node("objective_check", self.objective_check)
        graph.add_node("vlm_evaluate", self.vlm_evaluate)
        graph.add_node("record_failure", self.record_failure)
        graph.add_node("save_episode", self.save_episode)
        graph.add_node("collect_episodes", self.collect_episodes)
        graph.add_node("analyze_failures", self.analyze_failures)
        graph.add_node("propose_patch", self.propose_patch)
        graph.add_node("build_candidate", self.build_candidate)
        graph.add_node("compare", self.compare)
        graph.add_node("promote", lambda state: self.decide(state, True))
        graph.add_node("rollback", lambda state: self.decide(state, False))
        graph.add_node("next_round", self.next_round)
        graph.add_node("finish", self.finish)
        graph.add_edge(START, "load_campaign")
        graph.add_edge("load_campaign", "prepare_episode")
        graph.add_edge("prepare_episode", "generate")

        def route_success(stage: str, following: str):
            graph.add_conditional_edges(stage, lambda state: bool(state["error"]),
                                        {True: "record_failure", False: following})

        for node, next_node in (("generate", "validate"), ("repair", "validate"), ("validate", "render"),
                                ("render", "objective_check"), ("objective_check", "vlm_evaluate"),
                                ("vlm_evaluate", "save_episode")):
            route_success(node, next_node)
        graph.add_conditional_edges("record_failure", lambda state: state["retry"],
                                    ["repair", "render", "vlm_evaluate", "save_episode"])
        graph.add_conditional_edges("save_episode", self.next_sample, ["prepare_episode", "collect_episodes", "compare", "finish"])
        graph.add_edge("collect_episodes", "analyze_failures")
        graph.add_edge("analyze_failures", "propose_patch")
        graph.add_conditional_edges("propose_patch", lambda state: bool(state["patch"]), {True: "build_candidate", False: "finish"})
        graph.add_conditional_edges("build_candidate", lambda state: bool(state["candidate_version"]),
                                    {True: "prepare_episode", False: "finish"})
        graph.add_conditional_edges("compare", lambda state: state["comparison"]["promote"], {True: "promote", False: "rollback"})
        for node in ("promote", "rollback"):
            graph.add_conditional_edges(node, lambda state: state["round"] < self.service.settings["max_rounds"],
                                        {True: "next_round", False: "finish"})
        graph.add_edge("next_round", "prepare_episode")
        graph.add_edge("finish", END)
        return graph.compile(checkpointer=saver)


def execute(workflow: Workflow, campaign: str, checkpoint: Path, resume: bool = False) -> dict[str, Any]:
    checkpoint.parent.mkdir(parents=True, exist_ok=True)
    directory = workflow.service.runs / campaign
    directory.mkdir(parents=True, exist_ok=True)
    lock = sqlite3.connect(directory / "execution.sqlite3", timeout=0)
    try:
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as error:
            raise ValueError("Campaign is already running") from error
        return _execute_locked(workflow, campaign, checkpoint, resume)
    finally:
        lock.close()


def _execute_locked(workflow: Workflow, campaign: str, checkpoint: Path, resume: bool) -> dict[str, Any]:
    with SqliteSaver.from_conn_string(str(checkpoint)) as saver:
        graph = workflow.graph(saver)
        settings = workflow.service.settings
        steps = (settings["baseline_samples"] + settings["candidate_samples"]) * settings["max_rounds"]
        config = {"configurable": {"thread_id": campaign}, "recursion_limit": 30 + steps * 80}
        snapshot = graph.get_state(config)  # type: ignore[arg-type]
        if resume:
            if not snapshot.values:
                raise ValueError("No checkpoint exists for this campaign")
            if snapshot.next:
                graph.invoke(None, config)  # type: ignore[arg-type]
        else:
            if snapshot.values:
                raise ValueError("Campaign already exists. Use --resume or choose a new ID.")
            graph.invoke({"campaign": campaign}, config)  # type: ignore[arg-type]
    return read_json(workflow.service.runs / campaign / "summary.json")
