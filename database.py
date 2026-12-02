"""SQLite database helpers for the Smart Study Agent planner."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

DB_PATH = Path(__file__).resolve().parent / "study_planner.db"


@contextmanager
def get_connection(db_path: str | Path = DB_PATH) -> Iterator[sqlite3.Connection]:
    """Open a SQLite connection with row dicts and foreign keys enabled."""
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: str | Path = DB_PATH) -> None:
    """Create the subjects, tasks, and study_logs tables if they do not exist."""
    with get_connection(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS subjects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                exam_date TEXT NOT NULL,
                priority TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_id INTEGER NOT NULL,
                topic TEXT NOT NULL,
                scheduled_date TEXT NOT NULL,
                duration_hours REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                FOREIGN KEY (subject_id) REFERENCES subjects (id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS study_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL,
                summary TEXT NOT NULL
            );
            """
        )


def add_subject(
    name: str,
    exam_date: str,
    priority: str | int,
    db_path: str | Path = DB_PATH,
) -> int:
    """Insert a new subject and return its generated id."""
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "INSERT INTO subjects (name, exam_date, priority) VALUES (?, ?, ?)",
            (name, exam_date, str(priority)),
        )
        return int(cursor.lastrowid)


def add_task(
    subject_id: int,
    topic: str,
    scheduled_date: str,
    duration_hours: float,
    status: str = "pending",
    db_path: str | Path = DB_PATH,
) -> int:
    """Insert a new study task and return its generated id."""
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO tasks (subject_id, topic, scheduled_date, duration_hours, status)
            VALUES (?, ?, ?, ?, ?)
            """,
            (subject_id, topic, scheduled_date, duration_hours, status),
        )
        return int(cursor.lastrowid)


def get_all_subjects(db_path: str | Path = DB_PATH) -> list[dict[str, Any]]:
    """Return all subjects ordered by exam date and id."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT id, name, exam_date, priority FROM subjects ORDER BY exam_date, id"
        ).fetchall()
        return [dict(row) for row in rows]


def get_all_tasks(db_path: str | Path = DB_PATH) -> list[dict[str, Any]]:
    """Return all study tasks with their associated subject name."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                t.id,
                t.subject_id,
                s.name AS subject_name,
                t.topic,
                t.scheduled_date,
                t.duration_hours,
                t.status
            FROM tasks AS t
            JOIN subjects AS s ON s.id = t.subject_id
            ORDER BY t.scheduled_date, t.id
            """
        ).fetchall()
        return [dict(row) for row in rows]


def get_subjects_and_tasks(db_path: str | Path = DB_PATH) -> dict[str, list[dict[str, Any]]]:
    """Return all subjects and tasks in a single dictionary."""
    return {
        "subjects": get_all_subjects(db_path),
        "tasks": get_all_tasks(db_path),
    }


def mark_task_completed(task_id: int, db_path: str | Path = DB_PATH) -> bool:
    """Mark a task's status as 'completed'. Return True if the task existed."""
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "UPDATE tasks SET status = 'completed' WHERE id = ?",
            (task_id,),
        )
        return cursor.rowcount > 0


def reschedule_task(
    task_id: int,
    new_date: str,
    db_path: str | Path = DB_PATH,
) -> bool:
    """Update a task's scheduled_date to new_date. Return True if the task existed."""
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "UPDATE tasks SET scheduled_date = ? WHERE id = ?",
            (new_date, task_id),
        )
        return cursor.rowcount > 0


def add_study_log(date: str, summary: str, db_path: str | Path = DB_PATH) -> int:
    """Insert a study log entry and return its generated id."""
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "INSERT INTO study_logs (date, summary) VALUES (?, ?)",
            (date, summary),
        )
        return int(cursor.lastrowid)


def get_study_logs(db_path: str | Path = DB_PATH) -> list[dict[str, Any]]:
    """Return all study logs ordered by date descending and id descending."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT id, date, summary FROM study_logs ORDER BY date DESC, id DESC"
        ).fetchall()
        return [dict(row) for row in rows]


def seed_sample_data(db_path: str | Path = DB_PATH) -> bool:
    """Seed 3 sample subjects and 5 study tasks if the database is empty."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        subject_count = conn.execute("SELECT COUNT(*) FROM subjects").fetchone()[0]
        task_count = conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
        if subject_count > 0 or task_count > 0:
            return False

    sample_subjects = [
        ("Data Structures & Algorithms", "2026-12-10", "High"),
        ("Linear Algebra", "2026-12-14", "Medium"),
        ("Operating Systems", "2026-12-18", "High"),
    ]
    subject_ids: dict[str, int] = {}
    for name, exam_date, priority in sample_subjects:
        subject_ids[name] = add_subject(name, exam_date, priority, db_path=db_path)

    sample_tasks = [
        (subject_ids["Data Structures & Algorithms"], "Graph Traversal (BFS & DFS)", "2026-11-27", 2.0, "pending"),
        (subject_ids["Data Structures & Algorithms"], "Dynamic Programming Practice", "2026-11-28", 2.5, "pending"),
        (subject_ids["Linear Algebra"], "Eigenvalues and Eigenvectors", "2026-11-29", 1.5, "pending"),
        (subject_ids["Operating Systems"], "Process Scheduling & Deadlocks", "2026-11-30", 2.0, "pending"),
        (subject_ids["Operating Systems"], "Virtual Memory & Paging", "2026-12-01", 2.0, "pending"),
    ]
    for subject_id, topic, scheduled_date, duration_hours, status in sample_tasks:
        add_task(subject_id, topic, scheduled_date, duration_hours, status=status, db_path=db_path)

    return True


if __name__ == "__main__":
    init_db()
    seeded = seed_sample_data()
    data = get_subjects_and_tasks()
    print(f"Database initialized at: {DB_PATH}")
    print(f"Sample data seeded: {seeded}")
    print(f"Subjects ({len(data['subjects'])}): {data['subjects']}")
    print(f"Tasks ({len(data['tasks'])}): {data['tasks']}")
