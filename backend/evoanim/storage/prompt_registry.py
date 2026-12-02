from contextlib import contextmanager
import json
from pathlib import Path
import re
import sqlite3
from typing import Any

from ..validator import validate_json_schema
from . import write_text


class PromptRegistry:
    def __init__(self, directory: Path, initial: str):
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True)
        with self.transaction() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS versions (
                    version TEXT PRIMARY KEY, parent TEXT, status TEXT NOT NULL,
                    text TEXT NOT NULL, patch TEXT, attempt TEXT UNIQUE
                );
                CREATE TABLE IF NOT EXISTS champion (id INTEGER PRIMARY KEY CHECK(id=1), version TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS history (
                    id INTEGER PRIMARY KEY, action TEXT NOT NULL, version TEXT NOT NULL, reason TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
            """)
        with self.transaction() as db:
            db.execute("INSERT OR IGNORE INTO versions VALUES ('v000', NULL, 'promoted', ?, NULL, NULL)", (initial,))
            db.execute("INSERT OR IGNORE INTO champion VALUES (1, 'v000')")
            original = db.execute("SELECT text FROM versions WHERE version='v000'").fetchone()[0]
            self._materialize("v000", original)

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.directory / "registry.sqlite3", timeout=15)
        db.row_factory = sqlite3.Row
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def _materialize(self, version: str, text: str) -> None:
        path = self.directory / f"{version}.md"
        if path.exists():
            if path.read_text(encoding="utf-8") != text:
                raise ValueError(f"Immutable prompt file has been changed: {version}")
        else:
            write_text(path, text)

    def champion(self) -> str:
        with self.transaction() as db:
            return str(db.execute("SELECT version FROM champion WHERE id=1").fetchone()[0])

    def get(self, version: str) -> str:
        with self.transaction() as db:
            row = db.execute("SELECT text FROM versions WHERE version=?", (version,)).fetchone()
            if row is None:
                raise ValueError(f"Unknown prompt version: {version}")
            self._materialize(version, row["text"])
            return str(row["text"])

    def _patched_text(self, text: str, patch: dict[str, Any]) -> str:
        rule = patch["rule"].strip()
        if "\n" in rule or "\r" in rule:
            raise ValueError("A patch must add a single Markdown rule")
        normalize = lambda value: re.sub(r"[^\w]+", " ", value.casefold()).strip()
        if normalize(rule) in {normalize(line) for line in text.splitlines()}:
            raise ValueError("Duplicate skill rule")
        header = "## " + patch["section"]
        lines = text.splitlines()
        if lines.count(header) != 1:
            raise ValueError(f"Unknown or ambiguous skill section: {header}")
        start = lines.index(header) + 1
        end = next((i for i in range(start, len(lines)) if lines[i].startswith("## ")), len(lines))
        return "\n".join(lines[:start] + ["", "- " + rule] + lines[start:end] + lines[end:]).rstrip() + "\n"

    def create_candidate(self, parent: str, patch: dict[str, Any], attempt: str) -> str:
        validate_json_schema("patch", patch)
        serialized = json.dumps(patch, sort_keys=True)
        with self.transaction() as db:
            existing = db.execute("SELECT version, text, parent, patch FROM versions WHERE attempt=?", (attempt,)).fetchone()
            if existing is not None:
                if existing["parent"] != parent or existing["patch"] != serialized:
                    raise ValueError("Attempt ID already has a different patch")
                self._materialize(existing["version"], existing["text"])
                return str(existing["version"])
            row = db.execute("SELECT text, status FROM versions WHERE version=?", (parent,)).fetchone()
            if row is None or row["status"] != "promoted":
                raise ValueError("Expected a previously promoted parent")
            ancestor: str | None = parent
            while ancestor:
                item = db.execute("SELECT parent, patch FROM versions WHERE version=?", (ancestor,)).fetchone()
                if item["patch"] and json.loads(item["patch"])["expected_metric"] == patch["expected_metric"]:
                    raise ValueError("This prompt lineage already contains a patch for the same metric")
                ancestor = item["parent"]
            text = self._patched_text(row["text"], patch)
            sequence = db.execute("SELECT count(*) FROM versions").fetchone()[0]
            version = f"v{sequence:03d}"
            db.execute("INSERT INTO versions VALUES (?, ?, 'candidate', ?, ?, ?)", (version, parent, text, serialized, attempt))
            db.execute("INSERT INTO history(action, version, reason) VALUES ('propose', ?, ?)", (version, patch["patch_id"]))
        # The SQLite copy is authoritative and can repair an interrupted file export.
        self.get(version)
        return version

    def decide(self, candidate: str, promote: bool, reason: str) -> bool:
        with self.transaction() as db:
            row = db.execute("SELECT parent, status FROM versions WHERE version=?", (candidate,)).fetchone()
            if row is None or row["parent"] is None:
                raise ValueError(f"Unknown candidate: {candidate}")
            if row["status"] != "candidate":
                return bool(row["status"] == "promoted")
            champion = db.execute("SELECT version FROM champion WHERE id=1").fetchone()[0]
            if promote and champion != row["parent"]:
                promote, reason = False, "The champion changed while the candidate was being tested"
            status = "promoted" if promote else "rejected"
            db.execute("UPDATE versions SET status=? WHERE version=?", (status, candidate))
            if promote:
                db.execute("UPDATE champion SET version=? WHERE id=1", (candidate,))
            db.execute("INSERT INTO history(action, version, reason) VALUES (?, ?, ?)", (status, candidate, reason))
            return promote

    def rollback(self, version: str) -> str:
        with self.transaction() as db:
            current = db.execute("SELECT version FROM champion WHERE id=1").fetchone()[0]
            previous = current
            while previous != version:
                previous = db.execute("SELECT parent FROM versions WHERE version=?", (previous,)).fetchone()[0]
                if previous is None:
                    raise ValueError("A rollback target must be an ancestor of the champion")
            if version != current:
                db.execute("UPDATE champion SET version=? WHERE id=1", (version,))
                db.execute("INSERT INTO history(action, version, reason) VALUES ('rollback', ?, ?)",
                           (version, f"previous champion: {current}"))
            return version

    def history(self) -> list[dict[str, Any]]:
        with self.transaction() as db:
            return [dict(row) for row in db.execute("SELECT * FROM history ORDER BY id")]
