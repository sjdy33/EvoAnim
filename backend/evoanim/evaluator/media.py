import os
from pathlib import Path
import subprocess

import imageio_ffmpeg  # type: ignore[import-untyped]


def ffmpeg_path() -> str:
    return os.getenv("FFMPEG_PATH") or imageio_ffmpeg.get_ffmpeg_exe()


def extract_frames(video: Path, folder: Path, count: int, fps: int, total: int) -> list[tuple[float, Path]]:
    count = min(count, total)
    if count < 2:
        raise ValueError("At least two frames are required")
    folder.mkdir(parents=True, exist_ok=True)
    indices = [round(i * (total - 1) / (count - 1)) for i in range(count)]
    select = "+".join(f"eq(n\\,{index})" for index in indices)
    subprocess.run([ffmpeg_path(), "-v", "error", "-y", "-i", str(video), "-vf",
                    f"select={select},scale='min(640,iw)':-2", "-fps_mode", "vfr",
                    "-q:v", "3", "-threads", "1", str(folder / "frame-%02d.jpg")],
                   capture_output=True, check=True, timeout=90)
    output = [(index / fps, folder / f"frame-{number:02d}.jpg") for number, index in enumerate(indices, 1)]
    if any(not file.is_file() for _, file in output):
        raise ValueError("FFmpeg did not provide the requested frames")
    return output
