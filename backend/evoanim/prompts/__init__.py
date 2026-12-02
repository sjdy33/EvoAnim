from pathlib import Path

from ..config import ROOT

PROMPTS = ROOT / "prompts"


def read_prompt(name: str, directory: Path = PROMPTS) -> str:
    return (directory / name).read_text(encoding="utf-8")
