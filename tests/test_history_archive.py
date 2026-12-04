import sqlite3

import pytest

from reme_pace_adapter.history_archive import HistoryArchiveError, SQLiteHistoryArchive


def test_archive_reopens_and_recovers_exact_text(tmp_path):
    path = tmp_path / "history.sqlite3"
    original = "报告\nvalue=10 mm\n"
    with SQLiteHistoryArchive(path) as archive:
        reference = archive.store(original)
        assert archive.store(original) == reference
    with SQLiteHistoryArchive(path) as reopened:
        assert reopened.recover(reference) == original
        with pytest.raises(HistoryArchiveError):
            reopened.recover("../history.sqlite3")
        with pytest.raises(HistoryArchiveError):
            reopened.recover("sha256:" + "0" * 64)


def test_archive_rejects_corruption_on_read_and_write(tmp_path):
    path = tmp_path / "history.sqlite3"
    with SQLiteHistoryArchive(path) as archive:
        reference = archive.store("original")
    with sqlite3.connect(path) as conn:
        conn.execute("UPDATE tool_history SET content = ?", (b"modified",))
    with SQLiteHistoryArchive(path) as archive:
        with pytest.raises(HistoryArchiveError):
            archive.recover(reference)
        with pytest.raises(HistoryArchiveError):
            archive.store("original")
