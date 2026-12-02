import json
import os
from pathlib import Path
import subprocess
from typing import Any

from ..config import ROOT, read_yaml
from ..evaluator.media import ffmpeg_path


class RemotionRenderer:
    def __init__(self, config: dict[str, Any] | None = None):
        self.config = config if config is not None else read_yaml(ROOT / "configs/renderer.yaml")

    def render(self, scene: Path, run_id: str, folder: Path, seed: int) -> dict[str, Any]:
        renderer = ROOT / "renderer"
        env = {**os.environ, "FFMPEG_PATH": ffmpeg_path()}
        if not env.get("BROWSER_EXECUTABLE") and os.name == "nt":
            browser = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe"
            if browser.exists():
                env["BROWSER_EXECUTABLE"] = str(browser)
        process = subprocess.run([
            "node", "--import", "tsx", str(renderer / "src/render.ts"),
            "--scene", str(scene.resolve()), "--run-id", run_id, "--output", str((folder / "video.mp4").resolve()),
            "--seed", str(seed), "--concurrency", str(self.config["concurrency"]),
            "--contact-frames", str(self.config["contact_frames"]),
        ], cwd=renderer, env=env, capture_output=True, encoding="utf-8", errors="replace",
            timeout=self.config["render_timeout_seconds"], check=False)
        if process.returncode or not process.stdout.strip():
            raise ValueError("Remotion failed: " + (process.stderr or process.stdout)[-2200:])
        result = json.loads(process.stdout.splitlines()[-1])
        if result.get("run_id") != run_id or not result.get("render_success") or any(
            not Path(result[key]).is_file() for key in ("video_path", "contact_sheet", "telemetry_path")
        ):
            raise ValueError("Remotion did not produce all required artifacts")
        return result
