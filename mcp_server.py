"""FastMCP stdio server exposing study planner tools and overview resource."""

from __future__ import annotations

import logging
import sys
from datetime import date

from fastmcp import FastMCP

from database import (
    add_study_log as db_add_study_log,
    add_subject as db_add_subject,
    add_task as db_add_task,
    get_all_subjects as db_get_all_subjects,
    get_all_tasks as db_get_all_tasks,
    get_subjects_and_tasks as db_get_subjects_and_tasks,
    init_db as db_init_db,
    mark_task_completed as db_mark_task_completed,
    reschedule_task as db_reschedule_task,
)

# All logs must go to stderr so stdout stays reserved for MCP JSON-RPC frames.
logging.basicConfig(
    level=logging.INFO,
    stream=sys.stderr,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    force=True,
)
logger = logging.getLogger("smart_study_mcp")

db_init_db()

mcp = FastMCP(
    name="Smart Study Planner",
    instructions=(
        "Manage study subjects, scheduled study tasks, completion logs, "
        "and exam preparation schedules."
    ),
)


@mcp.tool()
def add_subject(name: str, exam_date: str, priority: str) -> str:
    """Add a new academic subject with an exam date and priority level.

    Args:
        name: Subject name (e.g., "Linear Algebra").
        exam_date: Exam date in YYYY-MM-DD format.
        priority: Priority level such as "High", "Medium", or "Low".
    """
    subject_id = db_add_subject(name=name, exam_date=exam_date, priority=priority)
    logger.info(
        "Added subject id=%s name=%r exam_date=%s priority=%s",
        subject_id,
        name,
        exam_date,
        priority,
    )
    return (
        f"Added subject '{name}' (ID: {subject_id}, "
        f"exam_date: {exam_date}, priority: {priority})."
    )


@mcp.tool()
def add_study_task(
    subject_id: int,
    topic: str,
    scheduled_date: str,
    duration_hours: float,
) -> str:
    """Schedule a new study task for an existing subject.

    Args:
        subject_id: Numeric ID of the subject this task belongs to.
        topic: Topic or study activity description.
        scheduled_date: Planned study date in YYYY-MM-DD format.
        duration_hours: Estimated study duration in hours.
    """
    subjects = {s["id"]: s for s in db_get_all_subjects()}
    if subject_id not in subjects:
        logger.warning("Attempted to add task for missing subject_id=%s", subject_id)
        return f"Subject with ID {subject_id} was not found."

    task_id = db_add_task(
        subject_id=subject_id,
        topic=topic,
        scheduled_date=scheduled_date,
        duration_hours=duration_hours,
    )
    subject_name = subjects[subject_id]["name"]
    logger.info(
        "Added task id=%s subject_id=%s topic=%r date=%s hours=%s",
        task_id,
        subject_id,
        topic,
        scheduled_date,
        duration_hours,
    )
    return (
        f"Added task #{task_id} for '{subject_name}': '{topic}' on "
        f"{scheduled_date} ({duration_hours}h, status: pending)."
    )


@mcp.tool()
def get_study_schedule() -> str:
    """Return all subjects and their scheduled study tasks formatted cleanly."""
    data = db_get_subjects_and_tasks()
    subjects = data["subjects"]
    tasks = data["tasks"]
    logger.info(
        "Fetched study schedule: %d subjects, %d tasks",
        len(subjects),
        len(tasks),
    )

    if not subjects and not tasks:
        return "No subjects or study tasks found in the study planner."

    lines: list[str] = ["=== Subjects ==="]
    if not subjects:
        lines.append("  (none)")
    else:
        for subj in subjects:
            lines.append(
                f"  [Subject #{subj['id']}] {subj['name']} | "
                f"Exam: {subj['exam_date']} | Priority: {subj['priority']}"
            )

    lines.append("")
    lines.append("=== Study Tasks ===")
    if not tasks:
        lines.append("  (none)")
    else:
        for task in tasks:
            lines.append(
                f"  [Task #{task['id']}] {task['scheduled_date']} | "
                f"{task['subject_name']} (Subject #{task['subject_id']}) - "
                f"{task['topic']} | {task['duration_hours']}h | Status: {task['status']}"
            )

    return "\n".join(lines)


@mcp.tool()
def mark_task_done(task_id: int) -> str:
    """Mark a study task as completed and record a brief entry in study_logs.

    Args:
        task_id: Numeric ID of the task to mark as completed.
    """
    tasks = {t["id"]: t for t in db_get_all_tasks()}
    task = tasks.get(task_id)
    if task is None:
        logger.warning("mark_task_done: task_id=%s not found", task_id)
        return f"Task #{task_id} was not found."

    if not db_mark_task_completed(task_id):
        logger.warning("mark_task_done: failed to update task_id=%s", task_id)
        return f"Task #{task_id} could not be updated."

    today_str = date.today().isoformat()
    log_summary = (
        f"Completed Task #{task_id}: {task['topic']} "
        f"({task['subject_name']}, {task['duration_hours']}h)"
    )
    log_id = db_add_study_log(date=today_str, summary=log_summary)
    logger.info("Marked task_id=%s completed and created study_log id=%s", task_id, log_id)
    return (
        f"Task #{task_id} ('{task['topic']}') marked as completed and "
        f"logged in study_logs (Log #{log_id}, date: {today_str})."
    )


@mcp.tool()
def reschedule_task(task_id: int, new_date: str) -> str:
    """Move a missed or pending study task to a new scheduled date.

    Args:
        task_id: Numeric ID of the task to reschedule.
        new_date: New scheduled date in YYYY-MM-DD format.
    """
    tasks = {t["id"]: t for t in db_get_all_tasks()}
    task = tasks.get(task_id)
    if task is None:
        logger.warning("reschedule_task: task_id=%s not found", task_id)
        return f"Task #{task_id} was not found."

    if task["status"] == "completed":
        logger.info("reschedule_task: task_id=%s is already completed", task_id)
        return f"Task #{task_id} ('{task['topic']}') is already completed and was not moved."

    old_date = task["scheduled_date"]
    if not db_reschedule_task(task_id=task_id, new_date=new_date):
        logger.warning("reschedule_task: failed to update task_id=%s", task_id)
        return f"Task #{task_id} could not be rescheduled."

    logger.info(
        "Rescheduled task_id=%s from %s to %s",
        task_id,
        old_date,
        new_date,
    )
    return (
        f"Rescheduled Task #{task_id} ('{task['topic']}') from "
        f"{old_date} to {new_date}."
    )


@mcp.resource("study://overview", mime_type="text/plain")
def get_study_overview() -> str:
    """Return a read-only summary of upcoming exams and pending study hours."""
    today = date.today()
    today_str = today.isoformat()
    data = db_get_subjects_and_tasks()
    subjects = data["subjects"]
    tasks = data["tasks"]
    logger.info("Serving study://overview resource")

    pending_tasks = [t for t in tasks if t["status"] != "completed"]
    total_pending_hours = sum(float(t["duration_hours"]) for t in pending_tasks)

    hours_by_subject: dict[int, float] = {}
    for task in pending_tasks:
        sid = task["subject_id"]
        hours_by_subject[sid] = hours_by_subject.get(sid, 0.0) + float(task["duration_hours"])

    upcoming_subjects = [s for s in subjects if s["exam_date"] >= today_str]

    lines = [
        f"Study Overview (as of {today_str})",
        f"Total Subjects: {len(subjects)} | Upcoming Exams: {len(upcoming_subjects)}",
        f"Pending Tasks: {len(pending_tasks)} | Total Pending Hours: {total_pending_hours:.1f}h",
        "",
        "Upcoming Exams:",
    ]

    if not upcoming_subjects:
        lines.append("  (no upcoming exams)")
    else:
        for subj in upcoming_subjects:
            exam_dt = date.fromisoformat(subj["exam_date"])
            days_left = (exam_dt - today).days
            pending_hrs = hours_by_subject.get(subj["id"], 0.0)
            lines.append(
                f"  - {subj['name']} (ID: {subj['id']}): {subj['exam_date']} "
                f"({days_left} days left, Priority: {subj['priority']}, "
                f"Pending: {pending_hrs:.1f}h)"
            )

    return "\n".join(lines)


if __name__ == "__main__":
    logger.info("Starting Smart Study Planner FastMCP server via stdio")
    mcp.run(transport="stdio", show_banner=False)
