"""Local, content-addressed storage for recoverable ReMe tool history.

The host owns the database location, access control, retention and backups.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import re
import sqlite3

_REFERENCE = re.compile(r"sha256:([0-9a-f]{64})\Z")


class HistoryArchiveError(RuntimeError):
    """The referenced archive entry is absent or fails integrity verification."""


class SQLiteHistoryArchive:
    """Persist exact UTF-8 tool results and verify their digest on recovery."""

    def __init__(self, path: Path | str) -> None:
        self._conn = sqlite3.connect(str(path))
        try:
            self._conn.execute("PRAGMA synchronous=FULL")
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS tool_history (digest TEXT PRIMARY KEY, content BLOB NOT NULL)"
            )
            self._conn.commit()
        except BaseException:
            self._conn.close()
            raise

    def store(self, text: str) -> str:
        if not isinstance(text, str):
            raise TypeError("tool result must be text")
        data = text.encode("utf-8")
        digest = hashlib.sha256(data).hexdigest()
        with self._conn:
            self._conn.execute("INSERT OR IGNORE INTO tool_history (digest, content) VALUES (?, ?)", (digest, data))
            row = self._conn.execute("SELECT content FROM tool_history WHERE digest = ?", (digest,)).fetchone()
            if row is None or row[0] != data:
                raise HistoryArchiveError("existing archive entry differs from its digest")
        return f"sha256:{digest}"

    def recover(self, reference: str) -> str:
        match = _REFERENCE.fullmatch(reference) if isinstance(reference, str) else None
        if match is None:
            raise HistoryArchiveError("invalid history archive reference")
        digest = match.group(1)
        row = self._conn.execute("SELECT content FROM tool_history WHERE digest = ?", (digest,)).fetchone()
        if row is None or not isinstance(row[0], bytes) or hashlib.sha256(row[0]).hexdigest() != digest:
            raise HistoryArchiveError("history archive entry missing or corrupted")
        try:
            return row[0].decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HistoryArchiveError("history archive entry is not UTF-8") from exc

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> SQLiteHistoryArchive:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()
