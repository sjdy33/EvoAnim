import json
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
import yaml

ROOT = Path(__file__).resolve().parents[2]


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def read_yaml(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8-sig"))


def load_env() -> None:
    load_dotenv(ROOT / ".env")
