"""SQLite 持久化：偏好与反馈都按 viewer 隔离，进程重启后仍然保留。"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "data" / "state.sqlite"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS preferences (
    viewer TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS feedback (
    viewer TEXT NOT NULL,
    game_id TEXT NOT NULL,
    action TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (viewer, game_id)
);
"""


class Store:
    def __init__(self, db_path: str | os.PathLike | None = None) -> None:
        self.db_path = str(db_path or os.environ.get("NBA_ASSISTANT_DB") or DEFAULT_DB)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._connect() as db:
            db.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.db_path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    # ------------------------------------------------------------ preferences
    def get_preferences(self, viewer: str) -> dict | None:
        with self._lock, self._connect() as db:
            row = db.execute(
                "SELECT payload FROM preferences WHERE viewer = ?", (viewer,)
            ).fetchone()
        return json.loads(row["payload"]) if row else None

    def save_preferences(self, viewer: str, preferences: dict) -> dict:
        payload = json.dumps(preferences, ensure_ascii=False, sort_keys=True)
        with self._lock, self._connect() as db:
            db.execute(
                "INSERT INTO preferences (viewer, payload) VALUES (?, ?) "
                "ON CONFLICT(viewer) DO UPDATE SET payload = excluded.payload, "
                "updated_at = datetime('now')",
                (viewer, payload),
            )
        return preferences

    # --------------------------------------------------------------- feedback
    def get_feedback(self, viewer: str) -> dict[str, str]:
        with self._lock, self._connect() as db:
            rows = db.execute(
                "SELECT game_id, action FROM feedback WHERE viewer = ?", (viewer,)
            ).fetchall()
        return {row["game_id"]: row["action"] for row in rows}

    def set_feedback(self, viewer: str, game_id: str, action: str | None) -> dict[str, str]:
        with self._lock, self._connect() as db:
            if action:
                db.execute(
                    "INSERT INTO feedback (viewer, game_id, action) VALUES (?, ?, ?) "
                    "ON CONFLICT(viewer, game_id) DO UPDATE SET action = excluded.action, "
                    "updated_at = datetime('now')",
                    (viewer, game_id, action),
                )
            else:
                db.execute(
                    "DELETE FROM feedback WHERE viewer = ? AND game_id = ?",
                    (viewer, game_id),
                )
        return self.get_feedback(viewer)