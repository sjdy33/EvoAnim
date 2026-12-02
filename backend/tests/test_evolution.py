from pathlib import Path

import pytest

from evoanim.config import ROOT, read_json, read_yaml
from evoanim.evaluator import MockEvaluator
from evoanim.generator import Generation, MockGenerator
from evoanim.graph import Services, Workflow, execute
from evoanim.prompts import read_prompt
from evoanim.storage import ExperimentStore, write_json
from evoanim.storage.prompt_registry import PromptRegistry
from test_evaluator import CANVAS, telemetry


class LocalRendererStub:
    def render(self, scene, run_id, folder, seed):
        contact = any(c["type"] == "pedal_ik" for c in read_json(scene)["constraints"])
        data = folder / "telemetry.json"
        write_json(data, telemetry(contact))
        for name in ("video.mp4", "contact_sheet.png"):
            (folder / name).write_bytes(b"renderer stub")
        return {"run_id": run_id, "render_success": True, "telemetry_path": str(data),
                "video_path": str(folder / "video.mp4"), "contact_sheet": str(folder / "contact_sheet.png")}


class NeedsRepair(MockGenerator):
    def generate(self, task, base, skill, seed, repair=""):
        if not repair:
            return Generation("mock", "{malformed", 0, "repair-fixture")
        assert "Diagnostics:" in repair
        return super().generate(task, base, skill, seed, repair)


def services(tmp_path: Path, demo=False, *, generator=None, **overrides):
    config = read_yaml(ROOT / "configs/evolution.yaml")
    config.update(baseline_samples=3, candidate_samples=3, **overrides)
    registry = PromptRegistry(tmp_path / "prompts", read_prompt("animation_skill/v000.md"))
    frozen = {name: read_prompt(name + ".md") for name in ("base_system", "evaluator", "evolver")}
    return Services(tmp_path / "runs", ExperimentStore(tmp_path / "experiment.db"), registry,
                    generator or MockGenerator(simulate_defect=True), MockEvaluator(), LocalRendererStub(),
                    {"id": "pelican_bicycle", "description": "fixed task", "canvas": CANVAS},
                    frozen, config, {}, 10, demo)


def test_real_langgraph_promotes_and_preserves_versions(tmp_path: Path):
    service = services(tmp_path)
    checkpoint = tmp_path / "checkpoints.db"
    workflow = Workflow(service)
    report = execute(workflow, "promote", checkpoint)
    assert report["status"] == "PROMOTED"
    assert report["episode_count"] == 6
    assert service.registry.champion() == "v001"
    assert "verifiable foot-to-pedal constraint" in service.registry.get("v001")
    assert service.registry.get("v000") == read_prompt("animation_skill/v000.md")
    assert execute(workflow, "promote", checkpoint, resume=True) == report
    assert service.registry.rollback("v000") == "v000"
    assert service.registry.get("v001")


def test_rolls_back_when_gain_does_not_pass_threshold(tmp_path: Path):
    service = services(tmp_path, minimum_score_gain=99)
    report = execute(Workflow(service), "reject", tmp_path / "checkpoints.db")
    assert report["status"] == "ROLLED_BACK"
    assert service.registry.champion() == "v000"
    assert service.registry.get("v001")
    assert service.registry.history()[-1]["action"] == "rejected"


def test_generation_repair_and_interrupted_checkpoint_resume(tmp_path: Path, monkeypatch):
    service = services(tmp_path, demo=True, generator=NeedsRepair())
    workflow = Workflow(service)
    original = workflow.render

    def interrupted(state):
        raise RuntimeError("forced interruption before render")

    monkeypatch.setattr(workflow, "render", interrupted)
    with pytest.raises(RuntimeError, match="forced interruption"):
        execute(workflow, "repair", tmp_path / "checkpoints.db")
    monkeypatch.setattr(workflow, "render", original)
    report = execute(workflow, "repair", tmp_path / "checkpoints.db", resume=True)
    assert report["status"] == "DEMO"
    attempt = service.runs / "repair/repair-r01-b01"
    assert (attempt / "generation-00.json").exists()
    assert (attempt / "generation-01.json").exists()
    assert (attempt / "failure-generation-00.json").exists()


def test_no_change_without_repeat_evidence_and_budget_limit(tmp_path: Path):
    service = services(tmp_path, generator=MockGenerator())
    workflow = Workflow(service)
    assert execute(workflow, "unchanged", tmp_path / "checkpoints.db")["status"] == "NO_CHANGE"
    with pytest.raises(ValueError, match="budget exhausted"):
        service.store.reserve_call("unchanged", "new-attempt", 6)
