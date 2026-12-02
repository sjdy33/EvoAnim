import json
import os
from pathlib import Path
import sqlite3
from tempfile import NamedTemporaryFile
from typing import Any


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", encoding="utf-8", newline="\n", dir=path.parent, delete=False) as temporary:
        temp = Path(temporary.name)
        try:
            temporary.write(text)
            temporary.flush()
            os.fsync(temporary.fileno())
        except BaseException:
            temporary.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def write_json(path: Path, value: Any) -> None:
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


class ExperimentStore:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS campaigns (
                    id TEXT PRIMARY KEY, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS episodes (
                    id TEXT PRIMARY KEY, campaign TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS model_calls (
                    campaign TEXT NOT NULL, attempt TEXT NOT NULL, PRIMARY KEY(campaign, attempt)
                );
            """)

    def connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=15)

    def save_campaign(self, campaign: str, payload: dict[str, Any]) -> None:
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO campaigns VALUES (?, ?)", (campaign, json.dumps(payload)))

    def save_episode(self, episode: str, campaign: str, payload: dict[str, Any]) -> None:
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO episodes VALUES (?, ?, ?)", (episode, campaign, json.dumps(payload)))

    def reserve_call(self, campaign: str, attempt: str, maximum: int) -> None:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM model_calls WHERE campaign=? AND attempt=?", (campaign, attempt)).fetchone():
                raise ValueError("A previous request was interrupted before its response could be saved")
            count = db.execute("SELECT count(*) FROM model_calls WHERE campaign=?", (campaign,)).fetchone()[0]
            if count >= maximum:
                raise ValueError("Campaign model call budget exhausted")
            db.execute("INSERT INTO model_calls VALUES (?, ?)", (campaign, attempt))
