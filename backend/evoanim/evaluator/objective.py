from collections.abc import Callable
import math
from typing import Any

CODES = {
    "task_format": "TASK_FORMAT",
    "moves_right": "INSUFFICIENT_RIGHTWARD_TRAVEL",
    "wheels_roll": "WHEEL_ROLL_MISMATCH",
    "crank_turns": "CRANK_NOT_TURNING",
    "rider_seated": "RIDER_NOT_SEATED",
    "feet_on_pedals": "FOOT_PEDAL_MISMATCH",
    "in_frame": "ASSET_OUT_OF_FRAME",
    "transforms_normal": "ABNORMAL_TRANSFORM",
}


def analyze(telemetry: dict[str, Any], expected: dict[str, int]) -> dict[str, Any]:
    canvas = telemetry["canvas"]
    frames = telemetry["frames"]
    count = len(frames)
    if not count:
        raise ValueError("Empty telemetry")
    seconds = count / canvas["fps"]
    observations = []

    def observation(check: str, failed: list[int], detail: str) -> None:
        if failed:
            observations.append({
                "code": CODES[check], "severity": "high", "evidence": detail, "confidence": 1.0,
                "time_range": [round(failed[0] / canvas["fps"], 4),
                               round(min(seconds, (failed[-1] + 1) / canvas["fps"]), 4)],
            })

    all_frames = list(range(count))
    format_ok = all(canvas[key] == expected[key] for key in expected) and count == canvas["duration_frames"]
    format_ok = format_ok and all(data["frame"] == i for i, data in enumerate(frames))
    observation("task_format", [] if format_ok else all_frames, "The canvas or frame sequence differs from the task.")
    checks = {key: False for key in CODES}
    checks["task_format"] = format_ok
    metrics: dict[str, Any] = {
        "rightward_displacement": 0.0, "wheel_rotation_error": None, "crank_turns": 0.0,
        "seated_rate": 0.0, "foot_contact_rate": 0.0, "in_frame_rate": 0.0,
    }
    bike_and_rider = [
        ([e for e in f["entities"] if e["asset_ref"] == "bicycle.side.v1"],
         [e for e in f["entities"] if e["asset_ref"] == "pelican.side.v1"]) for f in frames
    ]
    if any(len(bikes) != 1 or len(riders) != 1 for bikes, riders in bike_and_rider):
        observation("task_format", all_frames, "The task requires exactly one bicycle and one rider.")
        checks["task_format"] = False
        return _report(checks, metrics, observations, count)
    bikes = [pair[0][0] for pair in bike_and_rider]
    riders = [pair[1][0] for pair in bike_and_rider]

    def fraction(check: str, predicate: Callable[[int], bool], threshold: float, metric: str, detail: str) -> None:
        failed = [i for i in all_frames if not predicate(i)]
        rate = (count - len(failed)) / count
        metrics[metric] = round(rate, 6)
        checks[check] = rate >= threshold
        if not checks[check]:
            observation(check, failed, f"{detail} Affected frames: {len(failed)}/{count}.")

    x = [b["position"][0] for b in bikes]
    displacement = x[-1] - x[0]
    width, height = canvas["width"], canvas["height"]
    metrics["rightward_displacement"] = round(displacement, 3)
    checks["moves_right"] = displacement >= 0.4 * width and all(b >= a - 0.1 for a, b in zip(x, x[1:]))
    observation("moves_right", [] if checks["moves_right"] else all_frames, f"Measured displacement: {displacement:.2f}px.")

    radius = [
        60 * math.hypot(*b["transforms"]["front-wheel"][:2]) for b in bikes
    ]
    wheel_error = []
    for i in range(1, count):
        expected_degrees = math.degrees((x[i] - x[i - 1]) / max(radius[i], 1e-9))
        wheel_error.append(max(
            abs(bikes[i]["angles"][wheel] - bikes[i - 1]["angles"][wheel] - expected_degrees)
            for wheel in ("front_wheel", "rear_wheel")
        ))
    metrics["wheel_rotation_error"] = round(sum(wheel_error) / max(1, len(wheel_error)), 4)
    checks["wheels_roll"] = all(
        bikes[-1]["angles"][wheel] - bikes[0]["angles"][wheel] >= 360 for wheel in ("front_wheel", "rear_wheel")
    ) and metrics["wheel_rotation_error"] <= 1
    observation("wheels_roll", [] if checks["wheels_roll"] else all_frames,
                f"Mean step error across the two wheels: {metrics['wheel_rotation_error']}°.")

    crank = [b["angles"]["crank"] for b in bikes]
    metrics["crank_turns"] = round(abs(crank[-1] - crank[0]) / 360, 4)
    checks["crank_turns"] = metrics["crank_turns"] >= 2 and all(
        0.1 <= abs(right - left) <= 90 for left, right in zip(crank, crank[1:])
    )
    observation("crank_turns", [] if checks["crank_turns"] else all_frames,
                f"Crank made {metrics['crank_turns']} turns with a continuity check.")

    seat_error = [math.dist(r["anchors"]["pelvis"], b["anchors"]["seat"]) for b, r in zip(bikes, riders)]
    fraction("rider_seated", lambda i: seat_error[i] <= 30, 0.98, "seated_rate", "Pelvis is over 30 px from the seat.")
    foot_error = [
        max(math.dist(r["anchors"]["foot-near"], b["anchors"]["pedal-right"]),
            math.dist(r["anchors"]["foot-far"], b["anchors"]["pedal-left"]))
        for b, r in zip(bikes, riders)
    ]
    metrics["maximum_foot_error_px"] = round(max(foot_error), 4)
    fraction("feet_on_pedals", lambda i: foot_error[i] <= 5, 0.98, "foot_contact_rate",
             "At least one foot is over 5 px from its pedal.")
    fraction("in_frame", lambda i: all(
        left >= -1 and top >= -1 and right <= width + 1 and bottom <= height + 1
        for left, top, right, bottom in (e["bounds"] for e in frames[i]["entities"])
    ), 1.0, "in_frame_rate", "The projected asset bounds exceed the canvas.")

    def normal(i: int) -> bool:
        if i and abs(x[i] - x[i - 1]) > width / 10:
            return False
        return all(
            all(math.isfinite(v) and abs(v) < 1e7 for v in matrix)
            and 0.000001 <= matrix[0] * matrix[3] - matrix[1] * matrix[2] <= 625
            for e in frames[i]["entities"] for matrix in e["transforms"].values()
        )

    fraction("transforms_normal", normal, 1.0, "normal_transform_rate", "A transform was invalid or the bicycle jumped.")
    return _report(checks, metrics, observations, count)


def _report(checks, metrics, observations, count) -> dict[str, Any]:
    return {"version": "evoanim.objective.v1", "frame_count": count, "checks": checks,
            "metrics": metrics, "observations": observations, "passed": all(checks.values())}
