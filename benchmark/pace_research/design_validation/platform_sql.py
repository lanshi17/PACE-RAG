"""Private read-only SQL snapshot of one PACE review project, emitted to a protected file.

Run only inside the authorized local platform, with stdout redirected to private
storage. Never select login information, project tokens, or unrelated projects.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys


def snapshot(db, project):
    if type(project) is not int or project not in (59, 60):
        raise ValueError("this export is restricted to the R2 development assignments")
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA query_only=ON")
    db.execute("BEGIN")
    if db.execute("PRAGMA query_only").fetchone()[0] != 1:
        raise RuntimeError("query-only connection required")

    def rows(query):
        return [dict(r) for r in db.execute(query, (project,))]

    try:
        return {
            "format": "pace-r2-sql-readonly-v1",
            "project": rows(
                "SELECT id,title,label_config,description,show_skip_button,show_collab_predictions,"
                "enable_empty_annotation,maximum_annotations,show_annotation_history "
                "FROM project WHERE id=? AND deleted_at IS NULL"
            ),
            "tasks": rows(
                "SELECT id,data,project_id,is_labeled,total_annotations,cancelled_annotations,"
                "total_predictions,comment_count,unresolved_comment_count,meta "
                "FROM task WHERE project_id=? ORDER BY id"
            ),
            "annotations": rows(
                "SELECT id,task_id,project_id,result,was_cancelled,ground_truth,created_at,updated_at,"
                "lead_time,completed_by_id,import_id,bulk_created,parent_annotation_id,parent_prediction_id "
                "FROM task_completion WHERE project_id=? ORDER BY task_id,id"
            ),
            "draft_count": rows(
                "SELECT COUNT(*) AS n FROM tasks_annotationdraft d INNER JOIN task t ON t.id=d.task_id "
                "WHERE t.project_id=?"
            )[0]["n"],
        }
    finally:
        db.rollback()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=int, choices=(59, 60))
    args = parser.parse_args()
    if sys.stdout.isatty():
        raise SystemExit("redirect private data to a fresh protected file")
    conn = sqlite3.connect("file:/label-studio/data/label_studio.sqlite3?mode=ro", uri=True)
    try:
        json.dump(snapshot(conn, args.project), sys.stdout, ensure_ascii=False, sort_keys=True, indent=2)
    finally:
        conn.close()
