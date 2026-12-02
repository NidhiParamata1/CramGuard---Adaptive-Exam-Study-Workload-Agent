"""Streamlit web UI for the CramGuard — Adaptive Exam & Study Workload Agent."""

from __future__ import annotations

import json
import os
from datetime import date, datetime
from typing import Any

import streamlit as st

from agent import run_study_agent
from database import (
    add_study_log,
    get_all_subjects,
    get_all_tasks,
    get_study_logs,
    init_db,
    mark_task_completed,
    seed_sample_data,
)

DAILY_WORKLOAD_CAP_HOURS = 6.0

st.set_page_config(
    page_title="CramGuard — Adaptive Exam & Study Workload Agent",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Warm Cream & Beige palette with #C26D1F / #2E7D5B accents and crisp #2B2118 contrast.
st.markdown(
    """
    <style>
        .stApp {
            background-color: #FAF4E8;
            color: #2B2118;
        }
        section[data-testid="stSidebar"] {
            background-color: #F1E6D2;
            border-right: 1px solid #DFCFAF;
        }
        section[data-testid="stSidebar"] * {
            color: #2B2118;
        }
        div[data-testid="stMetric"] {
            background-color: #FFFDF9;
            border: 1px solid #DFCFAF;
            border-top: 3px solid #C26D1F;
            border-radius: 12px;
            padding: 10px 10px;
            box-shadow: 0 3px 10px rgba(43, 33, 24, 0.06);
            transition: border-color 0.16s ease, transform 0.16s ease, box-shadow 0.16s ease;
        }
        div[data-testid="stMetric"]:hover {
            border-color: #C26D1F;
            transform: translateY(-1px);
            box-shadow: 0 6px 16px rgba(194, 109, 31, 0.14);
        }
        div[data-testid="stMetricLabel"],
        div[data-testid="stMetricLabel"] > div,
        div[data-testid="stMetricLabel"] p {
            color: #5C4938;
            font-weight: 600;
            font-size: 0.78rem;
            line-height: 1.25;
            white-space: nowrap;
            overflow: visible;
            text-overflow: clip;
        }
        div[data-testid="stMetricValue"],
        div[data-testid="stMetricValue"] > div {
            color: #C26D1F;
            font-size: 1.55rem;
            line-height: 1.2;
            white-space: nowrap;
            overflow: visible;
            text-overflow: clip;
        }
        .subject-card {
            background-color: #FFFDF9;
            border: 1px solid #DFCFAF;
            border-left: 4px solid #2E7D5B;
            border-radius: 12px;
            padding: 12px 16px;
            margin-bottom: 10px;
            box-shadow: 0 3px 10px rgba(43, 33, 24, 0.06);
            transition: border-color 0.16s ease, transform 0.16s ease, box-shadow 0.16s ease;
        }
        .subject-card:hover {
            border-color: #C26D1F;
            border-left-color: #C26D1F;
            transform: translateY(-2px);
            box-shadow: 0 8px 20px rgba(194, 109, 31, 0.14);
        }
        .subject-title {
            font-size: 1.02rem;
            font-weight: 600;
            color: #2B2118;
            margin-bottom: 4px;
        }
        .subject-meta {
            font-size: 0.88rem;
            color: #5C4938;
        }
        .subject-meta b {
            color: #2B2118;
        }
        .subject-accent {
            color: #2E7D5B;
            font-weight: 600;
        }
        .badge-row {
            display: flex;
            flex-wrap: wrap;
            gap: 6px;
            margin-top: 6px;
        }
        .pill-badge {
            display: inline-block;
            padding: 2px 10px;
            border-radius: 999px;
            font-size: 0.76rem;
            font-weight: 600;
            line-height: 1.4;
        }
        .badge-high {
            background-color: #FDECE2;
            color: #9A4A0B;
            border: 1px solid #F3C4A3;
        }
        .badge-medium {
            background-color: #FEF3C7;
            color: #92400E;
            border: 1px solid #FDE68A;
        }
        .badge-low {
            background-color: #E6F4EE;
            color: #226347;
            border: 1px solid #B7DFCE;
        }
        .badge-urgent {
            background-color: #FDECE2;
            color: #9A4A0B;
            border: 1px solid #F3C4A3;
        }
        .badge-upcoming {
            background-color: #E6F4EE;
            color: #2E7D5B;
            border: 1px solid #B7DFCE;
        }
        .badge-past {
            background-color: #F1E6D2;
            color: #5C4938;
            border: 1px solid #DFCFAF;
        }
        .workload-card {
            background-color: #FFFDF9;
            border: 1px solid #DFCFAF;
            border-radius: 12px;
            padding: 12px 16px 8px 16px;
            margin: 10px 0 12px 0;
            box-shadow: 0 3px 10px rgba(43, 33, 24, 0.05);
        }
        .workload-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            font-size: 0.88rem;
            font-weight: 600;
            color: #2B2118;
            margin-bottom: 4px;
        }
        div[data-testid="stProgress"] > div > div > div > div {
            background-color: #C26D1F;
        }
        div.stButton > button {
            background-color: #FFFDF9;
            color: #2B2118;
            border: 1px solid #DFCFAF;
            border-radius: 10px;
            box-shadow: 0 2px 6px rgba(43, 33, 24, 0.05);
            transition: border-color 0.16s ease, background-color 0.16s ease, color 0.16s ease, transform 0.16s ease, box-shadow 0.16s ease;
        }
        div.stButton > button:hover {
            border-color: #C26D1F;
            background-color: #F7EBDA;
            color: #2B2118;
            transform: translateY(-1px);
            box-shadow: 0 5px 14px rgba(194, 109, 31, 0.14);
        }
        section[data-testid="stSidebar"] div.stButton > button:hover {
            border-color: #C26D1F;
            background-color: #EBD8BA;
            color: #2B2118;
        }
        div.stButton > button:focus-visible {
            outline: 2px solid #C26D1F;
            outline-offset: 2px;
        }
        div[data-testid="stDataFrame"] {
            background-color: #FFFDF9;
            border: 1px solid #DFCFAF;
            border-radius: 12px;
            color: #2B2118;
            box-shadow: 0 3px 10px rgba(43, 33, 24, 0.05);
        }
        div[data-testid="stDataFrame"] * {
            color: #2B2118;
        }
        div[data-testid="stExpander"] {
            background-color: #FFFDF9;
            border: 1px solid #DFCFAF;
            border-radius: 12px;
            color: #2B2118;
            box-shadow: 0 3px 10px rgba(43, 33, 24, 0.05);
        }
        .st-key-chat_panel {
            background-color: #EFE3CC;
            border: 1.5px solid #D4BE98;
            border-radius: 14px;
            padding: 16px 16px 14px 16px;
            box-shadow: 0 3px 12px rgba(43, 33, 24, 0.06);
        }
        .st-key-chat_scroll {
            background-color: #EFE3CC;
            border: 1px solid #D4BE98;
            border-radius: 12px;
            padding: 10px;
        }
        div[data-testid="stChatMessage"] {
            background-color: #FFFDF9;
            border: 1px solid #DFCFAF;
            border-radius: 12px;
            padding: 10px 14px;
            color: #2B2118;
            box-shadow: 0 3px 10px rgba(43, 33, 24, 0.05);
        }
        div[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarAssistant"]) {
            background-color: #FFFDF9;
            border: 1px solid #DFCFAF;
        }
        div[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
            background-color: #E6D3B3;
            border: 1px solid #D4BE98;
        }
        div[data-testid="stChatInput"],
        div[data-testid="stChatInput"] > div {
            background-color: #E6D3B3;
            border-color: #D4BE98;
            border-radius: 12px;
            color: #2B2118;
        }
        div[data-testid="stChatInput"] textarea {
            background-color: #E6D3B3;
            color: #2B2118;
        }
        div[data-testid="stChatInput"] textarea::placeholder {
            color: #5C4938;
        }
        div[data-testid="stChatMessage"] p,
        div[data-testid="stChatMessage"] li,
        div[data-testid="stExpander"] p,
        div[data-testid="stExpander"] li {
            color: #2B2118;
        }
        div[data-testid="stCaptionContainer"] p {
            color: #5C4938;
        }
    </style>
    """,
    unsafe_allow_html=True,
)


def _initialize_database() -> None:
    """Ensure SQLite tables exist and sample data is seeded on first run."""
    if not st.session_state.get("_db_ready"):
        init_db()
        seed_sample_data()
        st.session_state["_db_ready"] = True


def _initialize_session_state() -> None:
    """Initialize Streamlit chat history and provider defaults."""
    if "messages" not in st.session_state:
        st.session_state["messages"] = [
            {
                "role": "assistant",
                "content": (
                    "Hello! I am your **CramGuard — Adaptive Exam & Study Workload Agent** connected to "
                    "`study_planner.db` via FastMCP. Ask me to view your schedule, add a subject "
                    "or study task, mark a task done, or safely reschedule pending tasks."
                ),
                "tool_trace": [],
                "reflection_note": "",
            }
        ]
    if "pending_prompt" not in st.session_state:
        st.session_state["pending_prompt"] = None


def _render_sidebar() -> tuple[str, str, str]:
    """Render sidebar model controls and quick-action prompt buttons."""
    with st.sidebar:
        st.header("🧠 Model Settings")

        provider_label = st.radio(
            "Model Provider",
            options=["Ollama (Local)", "Groq (Cloud API)"],
            index=0,
        )
        provider_key = "ollama" if provider_label.startswith("Ollama") else "groq"

        if st.session_state.get("last_provider") != provider_key:
            st.session_state["model_name_input"] = (
                "mistral:7b" if provider_key == "ollama" else "llama-3.3-70b-versatile"
            )
            st.session_state["last_provider"] = provider_key

        model_name = st.text_input("Model Name", key="model_name_input")

        groq_api_key = ""
        if provider_key == "groq":
            groq_api_key = st.text_input(
                "GROQ_API_KEY",
                value=os.getenv("GROQ_API_KEY", ""),
                type="password",
                help="Required when using Groq Cloud API.",
            )

        st.divider()
        st.subheader("✨ Quick-Action Prompts")
        quick_prompts = [
            ("📚", "Show my current study schedule"),
            ("⏱️", "I missed today's study session—reschedule my pending tasks safely"),
            ("🛡️", "Add a new subject Operating Systems with exam in 10 days"),
        ]
        for idx, (icon, prompt_text) in enumerate(quick_prompts):
            if st.button(f"{icon} {prompt_text}", key=f"quick_prompt_{idx}", width="stretch"):
                st.session_state["pending_prompt"] = prompt_text

        st.divider()
        if st.button("✨ Clear Chat History", width="stretch"):
            st.session_state["messages"] = st.session_state["messages"][:1]
            st.rerun()

    return provider_key, model_name.strip(), groq_api_key.strip()


def _render_revision_suggestions(
    subjects: list[dict[str, Any]],
    pending_tasks: list[dict[str, Any]],
    today: date,
) -> None:
    """Display post-completion revision & mock-test suggestions for cleared subjects."""
    if not subjects:
        return

    pending_by_subject: dict[int, int] = {}
    for task in pending_tasks:
        sid = task["subject_id"]
        pending_by_subject[sid] = pending_by_subject.get(sid, 0) + 1

    upcoming_cleared: list[tuple[dict[str, Any], int]] = []
    for subj in subjects:
        if pending_by_subject.get(subj["id"], 0) != 0:
            continue
        try:
            exam_dt = datetime.strptime(subj["exam_date"], "%Y-%m-%d").date()
        except ValueError:
            continue
        days_left = (exam_dt - today).days
        if days_left >= 0:
            upcoming_cleared.append((subj, days_left))

    all_cleared = len(pending_tasks) == 0
    if not all_cleared and not upcoming_cleared:
        return

    st.markdown("#### ✨ Post-Completion Revision & Next-Cycle Suggestions")
    if all_cleared:
        st.success(
            "All pending study tasks across every subject are completed! "
            + (
                "Schedule a targeted revision & mock test before your upcoming exam(s):"
                if upcoming_cleared
                else "No upcoming exams remain—add a new subject in chat to start your next study cycle."
            )
        )

    for subj, days_left in upcoming_cleared:
        timing = "today" if days_left == 0 else f"in {days_left} day(s)"
        callout_text = (
            f"**{subj['name']}** has **0 pending tasks** remaining ahead of its exam on "
            f"**{subj['exam_date']}** ({timing}). Lock in retention with a 2-hour revision "
            f"and mock test session."
        )
        if not all_cleared:
            st.info(callout_text)
        else:
            st.caption(callout_text)

        btn_label = f"✨ Schedule 2h Revision & Mock Test for {subj['name']}"
        if st.button(btn_label, key=f"revision_suggest_{subj['id']}", width="stretch"):
            st.session_state["pending_prompt"] = (
                f"Subject '{subj['name']}' (Subject #{subj['id']}) has 0 pending tasks remaining "
                f"and its exam date is {subj['exam_date']}. Schedule a 2-hour revision and mock "
                f"test study task for Subject #{subj['id']} ('{subj['name']}') on a valid date "
                f"between {today.isoformat()} and {subj['exam_date']} while respecting the "
                f"6-hour/day study workload cap."
            )


def _priority_badge_class(priority: str) -> str:
    """Return CSS class name for a subject priority badge."""
    normalized = priority.strip().lower()
    if normalized == "high":
        return "badge-high"
    if normalized == "medium":
        return "badge-medium"
    return "badge-low"


def _render_workload_cap(pending_tasks: list[dict[str, Any]], today: date) -> None:
    """Render Today's Workload vs. 6h Cap progress bar and status badge."""
    today_str = today.isoformat()
    today_hours = sum(
        float(t["duration_hours"])
        for t in pending_tasks
        if t["scheduled_date"] == today_str
    )
    ratio = min(today_hours / DAILY_WORKLOAD_CAP_HOURS, 1.0)
    if today_hours > DAILY_WORKLOAD_CAP_HOURS:
        status_badge = '<span class="pill-badge badge-high">Over 6h Cap</span>'
    elif today_hours == DAILY_WORKLOAD_CAP_HOURS:
        status_badge = '<span class="pill-badge badge-medium">At 6h Cap</span>'
    else:
        status_badge = '<span class="pill-badge badge-upcoming">Within Cap</span>'

    st.markdown(
        f"""
        <div class="workload-card">
            <div class="workload-header">
                <span>⏱️ Today's Workload vs. 6h Cap ({today_str})</span>
                <span>{today_hours:.1f}h / {DAILY_WORKLOAD_CAP_HOURS:.0f}h &nbsp; {status_badge}</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.progress(ratio)


def _render_dashboard() -> None:
    """Render the live SQLite-backed study dashboard in the left column."""
    st.subheader("📚 Live Study Dashboard")

    subjects = get_all_subjects()
    tasks = get_all_tasks()
    logs = get_study_logs()

    pending_tasks = [t for t in tasks if t["status"] != "completed"]
    completed_tasks = [t for t in tasks if t["status"] == "completed"]
    pending_hours = sum(float(t["duration_hours"]) for t in pending_tasks)

    m1, m2, m3 = st.columns([0.85, 1.05, 1.1], gap="small")
    m1.metric("📚 Subjects", len(subjects))
    m2.metric("⏱️ Pending Tasks", len(pending_tasks))
    m3.metric("⏱️ Pending Hours", f"{pending_hours:.1f}h")

    today = date.today()
    _render_workload_cap(pending_tasks, today)
    _render_revision_suggestions(subjects, pending_tasks, today)

    st.markdown("#### 📚 Upcoming Subjects & Exams")
    if not subjects:
        st.info("No subjects added yet. Use the chat to add a subject.")
    else:
        for subj in subjects:
            try:
                exam_dt = datetime.strptime(subj["exam_date"], "%Y-%m-%d").date()
                days_left = (exam_dt - today).days
                if days_left > 0:
                    countdown = f"{days_left} days left"
                    days_badge_cls = "badge-urgent" if days_left <= 3 else "badge-upcoming"
                elif days_left == 0:
                    countdown = "Exam Today"
                    days_badge_cls = "badge-urgent"
                else:
                    countdown = f"{abs(days_left)} days ago"
                    days_badge_cls = "badge-past"
            except ValueError:
                countdown = "Invalid date"
                days_badge_cls = "badge-past"

            subj_pending_hrs = sum(
                float(t["duration_hours"])
                for t in pending_tasks
                if t["subject_id"] == subj["id"]
            )
            priority_cls = _priority_badge_class(str(subj["priority"]))
            st.markdown(
                f"""
                <div class="subject-card">
                    <div class="subject-title">📚 #{subj['id']} — {subj['name']}</div>
                    <div class="subject-meta">
                        Exam: <b>{subj['exam_date']}</b> &nbsp;|&nbsp;
                        Pending: <b>{subj_pending_hrs:.1f}h</b>
                    </div>
                    <div class="badge-row">
                        <span class="pill-badge {priority_cls}">Priority: {subj['priority']}</span>
                        <span class="pill-badge {days_badge_cls}">{countdown}</span>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.markdown("#### ✅ Study Tasks")
    if not tasks:
        st.info("No study tasks scheduled yet.")
    else:
        subject_options = ["All Subjects", *[s["name"] for s in subjects]]
        selected_subject = st.selectbox(
            "Filter tasks by subject",
            options=subject_options,
            key="task_subject_filter",
        )
        filtered_tasks = (
            tasks
            if selected_subject == "All Subjects"
            else [t for t in tasks if t["subject_name"] == selected_subject]
        )

        if not filtered_tasks:
            st.info(f"No study tasks found for {selected_subject}.")
        else:
            task_rows: list[dict[str, Any]] = [
                {
                    "id": t["id"],
                    "subject": t["subject_name"],
                    "topic": t["topic"],
                    "scheduled_date": t["scheduled_date"],
                    "duration_hours": t["duration_hours"],
                    "status": t["status"],
                }
                for t in filtered_tasks
            ]
            st.dataframe(
                task_rows,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "id": st.column_config.NumberColumn("ID", width="small"),
                    "subject": st.column_config.TextColumn("Subject"),
                    "topic": st.column_config.TextColumn("Topic"),
                    "scheduled_date": st.column_config.TextColumn("Scheduled Date"),
                    "duration_hours": st.column_config.NumberColumn("Hours", format="%.1f h"),
                    "status": st.column_config.TextColumn("Status"),
                },
            )

        filtered_pending = [t for t in filtered_tasks if t["status"] != "completed"]
        if filtered_pending:
            task_lookup = {t["id"]: t for t in filtered_pending}
            sel_col, btn_col = st.columns([2.2, 1.0], gap="small")
            with sel_col:
                selected_task_id = st.selectbox(
                    "Select a pending task to complete",
                    options=list(task_lookup.keys()),
                    format_func=lambda tid: (
                        f"#{tid} • {task_lookup[tid]['topic']} "
                        f"({task_lookup[tid]['scheduled_date']}, {task_lookup[tid]['duration_hours']}h)"
                    ),
                    key="quick_complete_task_id",
                    label_visibility="collapsed",
                )
            with btn_col:
                if st.button("✅ Complete Task", key="quick_complete_btn", use_container_width=True):
                    chosen = task_lookup[selected_task_id]
                    if mark_task_completed(selected_task_id):
                        add_study_log(
                            today.isoformat(),
                            f"Completed Task #{selected_task_id}: {chosen['topic']} "
                            f"({chosen['subject_name']}, {chosen['duration_hours']}h)",
                        )
                        st.rerun()

    with st.expander(f"✨ Recent Study Logs ({len(logs)}) • ✅ Completed Tasks ({len(completed_tasks)})"):
        if not logs:
            st.caption("No completed study sessions logged yet.")
        else:
            for entry in logs[:10]:
                st.write(f"- **{entry['date']}**: {entry['summary']}")


def _render_tool_trace(tool_trace: list[dict[str, Any]], reflection_note: str) -> None:
    """Render an expandable MCP Tool & Reflection Trace panel under an assistant reply."""
    if not tool_trace and not reflection_note:
        return

    with st.expander("🛡️ MCP Tool & Reflection Trace", expanded=False):
        if tool_trace:
            for idx, item in enumerate(tool_trace, start=1):
                step_label = item.get("step", "?")
                tool_name = item.get("tool", "unknown")
                status_tag = "ERROR" if item.get("is_error") else "OK"
                st.markdown(f"**Call {idx}** (Step `{step_label}`) — `{tool_name}` [{status_tag}]")
                st.caption("Input arguments:")
                st.code(json.dumps(item.get("arguments", {}), indent=2), language="json")
                st.caption("Output:")
                st.code(str(item.get("result", "")), language="text")
        else:
            st.caption("No MCP tool calls were executed for this turn.")

        if reflection_note:
            st.markdown("**Reflection Check:**")
            st.info(reflection_note)


def _render_chat_panel(provider_key: str, model_name: str, groq_api_key: str) -> None:
    """Render the Agent Chat & MCP Trace column."""
    with st.container(key="chat_panel"):
        st.subheader("🧠 Agent Chat & MCP Trace")

        chat_container = st.container(height=540, key="chat_scroll")
        with chat_container:
            for msg in st.session_state["messages"]:
                with st.chat_message(msg["role"]):
                    st.markdown(msg["content"])
                    if msg["role"] == "assistant":
                        _render_tool_trace(
                            msg.get("tool_trace", []),
                            msg.get("reflection_note", ""),
                        )

        typed_prompt = st.chat_input("Ask to view, add, complete, or reschedule study tasks...")
        active_prompt = typed_prompt or st.session_state.pop("pending_prompt", None)

        if active_prompt:
            st.session_state["messages"].append({"role": "user", "content": active_prompt})
            with chat_container:
                with st.chat_message("user"):
                    st.markdown(active_prompt)

                with st.chat_message("assistant"):
                    with st.spinner(f"Running ReAct + Reflection agent ({provider_key}: {model_name})..."):
                        try:
                            result = run_study_agent(
                                user_message=active_prompt,
                                model_provider=provider_key,
                                model_name=model_name,
                                groq_api_key=groq_api_key,
                            )
                            reply_text = result.get("reply") or "Done."
                            tool_trace = result.get("tool_trace", [])
                            reflection_note = result.get("reflection_note", "")
                        except Exception as exc:
                            reply_text = f"Agent error: {exc}"
                            tool_trace = []
                            reflection_note = ""

            st.session_state["messages"].append(
                {
                    "role": "assistant",
                    "content": reply_text,
                    "tool_trace": tool_trace,
                    "reflection_note": reflection_note,
                }
            )
            st.rerun()


def main() -> None:
    """Run the Streamlit CramGuard — Adaptive Exam & Study Workload Agent application."""
    _initialize_database()
    _initialize_session_state()

    st.title("🛡️ CramGuard — Adaptive Exam & Study Workload Agent")
    st.caption(
        "✨ ReAct + Reflection AI Study Assistant powered by FastMCP (stdio) and SQLite"
    )

    provider_key, model_name, groq_api_key = _render_sidebar()
    left_col, right_col = st.columns([1.1, 1.2], gap="large")

    with left_col:
        _render_dashboard()

    with right_col:
        _render_chat_panel(provider_key, model_name, groq_api_key)


if __name__ == "__main__":
    main()
