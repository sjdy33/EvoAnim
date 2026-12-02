from dataclasses import dataclass
from hashlib import sha256
from math import ceil
from statistics import mean
from typing import Any

from ..validator import validate_json_schema


@dataclass(frozen=True)
class Rule:
    code: str
    metric: str
    section: str
    text: str
    hypothesis: str
    risk: str
    direction: int = 1


RULES = [
    Rule("FOOT_PEDAL_MISMATCH", "foot_contact_rate", "Vehicle Animation",
         "Check every cyclist has a verifiable foot-to-pedal constraint linking both leg endpoints to opposite pedals for the entire crank cycle.",
         "A missing foot constraint leaves the leg pose independent of the crank.",
         "A seat offset outside the IK reach may still leave a foot short of its pedal."),
    Rule("WHEEL_ROLL_MISMATCH", "wheel_rotation_error", "Vehicle Animation",
         "For each rolling wheel, use its radius from the asset rig and make the wheel-roll interval cover the same interval as root travel.",
         "Missing or mismatched roll settings make wheel motion diverge from ground movement.",
         "A different asset can use another wheel radius.", -1),
    Rule("RIDER_NOT_SEATED", "seated_rate", "Vehicle Animation",
         "Link the rider's pelvis to the moving seat for the full ride and use small offsets that preserve the seated pose.",
         "Without an attachment, the seat travels independently of the rider.",
         "Large secondary-motion offsets can shift the rider away from the seat."),
    Rule("CRANK_NOT_TURNING", "crank_turns", "Vehicle Animation",
         "Use a separate crank cycle spanning the active ride with multiple rotations and a cadence suitable for the clip duration.",
         "A missing or truncated crank cycle leaves the rider's pedaling unreadable.",
         "Excessive crank speed can make the pedaling harder to read."),
    Rule("INSUFFICIENT_RIGHTWARD_TRAVEL", "rightward_displacement", "Scene Planning",
         "Plan explicit start and end positions across the frame before adding secondary motion, and keep the main direction continuous.",
         "Missing or short translation fails to carry the action across the canvas.",
         "Increased travel can push the silhouette outside the camera bounds."),
    Rule("ASSET_OUT_OF_FRAME", "in_frame_rate", "Scene Planning",
         "Check the full transformed silhouette at travel endpoints and keep enough clearance for wheels, beaks and moving limb tips.",
         "Root positions alone do not account for asset size and camera projection.",
         "Excessive clearance can reduce the required travel distance."),
]


def _explained(rule: Rule, scene: dict[str, Any]) -> bool:
    bike = next((e["id"] for e in scene["entities"] if e["asset_ref"] == "bicycle.side.v1"), None)
    rider = next((e["id"] for e in scene["entities"] if e["asset_ref"] == "pelican.side.v1"), None)
    if not bike or not rider:
        return False
    motions = [m for m in scene["motions"] if m["target"]["entity"] == bike]
    constraints = scene["constraints"]
    if rule.metric == "foot_contact_rate":
        return not any(c["type"] == "pedal_ik" and c["rider"] == rider and c["bicycle"] == bike for c in constraints)
    if rule.metric == "seated_rate":
        return not any(c["type"] == "attach" and c["source"] == {"entity": rider, "anchor": "pelvis"}
                       and c["destination"] == {"entity": bike, "anchor": "seat"} for c in constraints)
    if rule.metric == "crank_turns":
        return not any(m["type"] == "pedal_cycle" and (m["end"] - m["start"]) / m["period"] >= 2 for m in motions)
    travel = [m for m in motions if m["type"] in {"translate", "follow_path"} and "part" not in m["target"]]
    if rule.metric == "wheel_rotation_error":
        rolls = [m for m in motions if m["type"] == "roll_with_translation" and m["radius"] == 60]
        return len({m["target"]["part"] for m in rolls}) != 2 or any(not any(
            m["start"] <= t["start"] and m["end"] >= t["end"] for m in rolls if m["target"]["part"] == wheel
        ) for t in travel for wheel in ("front-wheel", "rear-wheel"))
    if rule.metric == "rightward_displacement":
        return not any(
            ((m["to"][0] - m["from"][0]) if m["type"] == "translate" else (m["points"][-1][0] - m["points"][0][0]))
            >= 0.4 * scene["canvas"]["width"] for m in travel
        )
    camera = scene["camera"]
    return bool(travel or camera.get("zoom", 1) > 1 or camera.get("x", 0) or camera.get("y", 0))


def analyze_failures(episodes: list[dict[str, Any]], minimum: int, skill: str) -> list[dict[str, Any]]:
    findings = []
    for rule in RULES:
        evidence = {}
        visual_evidence = []
        for episode in episodes:
            if episode["status"] != "completed" or rule.text in skill:
                continue
            objective = any(o["code"] == rule.code for o in episode["objective"]["observations"])
            visual = episode["evaluation"]["source"] == "vlm" and any(
                o["code"] == rule.code and o["confidence"] >= 0.75 and o["severity"] in {"medium", "high"}
                for o in episode["evaluation"]["observations"]
            )
            if (objective or visual) and _explained(rule, episode["scene"]):
                evidence[episode["seed"]] = episode["run_id"]
                if visual:
                    visual_evidence.append(episode["run_id"])
        if len(evidence) >= minimum:
            findings.append({"code": rule.code, "metric": rule.metric, "evidence_ids": list(evidence.values()),
                             "visual_evidence_ids": visual_evidence})
    return sorted(findings, key=lambda item: -len(item["evidence_ids"]))


def propose_patch(findings: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not findings:
        return None
    finding = findings[0]
    rule = next(rule for rule in RULES if rule.code == finding["code"])
    evidence = finding["evidence_ids"]
    digest = sha256(("|".join(evidence) + "|" + rule.metric).encode()).hexdigest()[:16]
    patch = {"patch_id": f"patch_{digest}", "operation": "add", "section": rule.section, "rule": rule.text,
             "evidence_ids": evidence, "hypothesis": rule.hypothesis, "expected_metric": rule.metric,
             "regression_risks": [rule.risk]}
    validate_json_schema("patch", patch)
    return patch


def compare(baseline: list[dict[str, Any]], candidate: list[dict[str, Any]], patch: dict[str, Any],
            settings: dict[str, Any]) -> dict[str, Any]:
    by_seed = {episode["seed"]: episode for episode in baseline}
    metric = patch["expected_metric"]
    direction = next(rule.direction for rule in RULES if rule.metric == metric)
    pairs: list[dict[str, Any]] = []
    for episode in candidate:
        champion = by_seed.get(episode["seed"])
        if champion is None or episode["status"] != "completed" or champion["status"] != "completed":
            return {"promote": False, "reason": "Incomplete matched comparison", "pairs": pairs}
        before, after = champion["objective"], episode["objective"]
        before_eval, after_eval = champion["evaluation"], episode["evaluation"]
        if (before_eval["model"], before_eval["rubric_version"], before_eval["source"]) != (
            after_eval["model"], after_eval["rubric_version"], after_eval["source"]
        ):
            return {"promote": False, "reason": "Evaluator changed between samples", "pairs": pairs}
        if before["metrics"].get(metric) is None or after["metrics"].get(metric) is None:
            return {"promote": False, "reason": "Expected metric is unavailable", "pairs": pairs}
        pairs.append({
            "seed": episode["seed"], "baseline": champion["run_id"], "candidate": episode["run_id"],
            "score_gain": round(after_eval["overall_score"] - before_eval["overall_score"], 4),
            "metric_gain": round(direction * (after["metrics"][metric] - before["metrics"][metric]), 6),
            "objective_passed": after["passed"],
            "hard_regressions": [key for key, value in before_eval["hard_constraints"].items()
                                 if value and not after_eval["hard_constraints"][key]],
            "visual_rejected": after_eval["verdict"] == "rejected",
        })
    expected = settings["candidate_samples"]
    if len(pairs) != expected or len({p["seed"] for p in pairs}) != expected:
        return {"promote": False, "reason": "Insufficient unique A/B pairs", "pairs": pairs}
    score_gain, metric_gain = mean(p["score_gain"] for p in pairs), mean(p["metric_gain"] for p in pairs)
    wins = sum(p["score_gain"] > 0 and p["metric_gain"] >= settings["minimum_metric_gain"] for p in pairs)
    passes = all(p["objective_passed"] and not p["hard_regressions"] and not p["visual_rejected"] for p in pairs)
    promoted = (passes and wins >= ceil(expected * settings["minimum_win_rate"])
                and score_gain >= settings["minimum_score_gain"] and metric_gain >= settings["minimum_metric_gain"])
    return {"promote": promoted, "reason": "Matched improvement" if promoted else "Insufficient improvement or regression",
            "pairs": pairs, "metric": metric, "mean_score_gain": round(score_gain, 4),
            "mean_metric_gain": round(metric_gain, 6), "wins": wins}
