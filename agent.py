"""ReAct + Reflection MCP client agent for the Smart Study Planner."""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import ollama
from fastmcp import Client
from fastmcp.client.transports import StdioTransport
from groq import Groq

PROJECT_DIR = Path(__file__).resolve().parent
MCP_SERVER_PATH = PROJECT_DIR / "mcp_server.py"

MAX_REACT_STEPS = 5
MAX_DAILY_HOURS = 6.0
MAX_RESPONSE_TOKENS = 512
REFLECTION_MAX_TOKENS = 256
DEFAULT_GROQ_MODEL = "llama-3.3-70b-versatile"
WRITE_TOOLS = frozenset({"add_subject", "add_study_task", "reschedule_task", "mark_task_done"})

_SUBJECT_RE = re.compile(
    r"^\s*\[Subject #(?P<id>\d+)\]\s+(?P<name>.+?)\s+\|\s+"
    r"Exam:\s+(?P<exam_date>\d{4}-\d{2}-\d{2})\s+\|\s+Priority:\s+(?P<priority>.+?)\s*$"
)
_TASK_RE = re.compile(
    r"^\s*\[Task #(?P<id>\d+)\]\s+(?P<scheduled_date>\d{4}-\d{2}-\d{2})\s+\|\s+"
    r"(?P<subject_name>.+?)\s+\(Subject #(?P<subject_id>\d+)\)\s+-\s+"
    r"(?P<topic>.+?)\s+\|\s+(?P<duration_hours>\d+(?:\.\d+)?)h\s+\|\s+Status:\s+(?P<status>\S+)\s*$"
)


def _mcp_tool_to_llm_schema(tool: Any) -> dict[str, Any]:
    """Convert an MCP tool descriptor to an Ollama/OpenAI function-calling schema."""
    raw_schema = getattr(tool, "input_schema", None) or getattr(tool, "inputSchema", None) or {}
    parameters = dict(raw_schema)
    parameters.setdefault("type", "object")
    parameters.setdefault("properties", {})
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description or "",
            "parameters": parameters,
        },
    }


def _extract_resource_text(contents: list[Any]) -> str:
    """Extract plain text from a fastmcp read_resource result."""
    parts: list[str] = []
    for item in contents:
        text = getattr(item, "text", None)
        if text is not None:
            parts.append(str(text))
        else:
            parts.append(str(item))
    return "\n".join(parts).strip()


def _extract_tool_result_text(result: Any) -> str:
    """Extract plain text from a fastmcp call_tool result."""
    content = getattr(result, "content", None)
    if not content:
        return str(result)
    parts: list[str] = []
    for item in content:
        text = getattr(item, "text", None)
        if text is not None:
            parts.append(str(text))
        else:
            parts.append(str(item))
    return "\n".join(parts).strip()


def _parse_arguments(raw_args: Any) -> dict[str, Any]:
    """Normalize tool call arguments into a dictionary."""
    if isinstance(raw_args, dict):
        return raw_args
    if isinstance(raw_args, str):
        raw_args = raw_args.strip()
        if not raw_args:
            return {}
        try:
            parsed = json.loads(raw_args)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


def _coerce_tool_arguments(
    tool_name: str,
    arguments: dict[str, Any],
    tool_schemas: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Coerce stringified numeric arguments to integer/float when expected by schema."""
    schema = tool_schemas.get(tool_name, {})
    props = schema.get("function", {}).get("parameters", {}).get("properties", {})
    coerced = dict(arguments)
    for key, value in list(coerced.items()):
        prop_type = props.get(key, {}).get("type")
        if prop_type == "integer" and isinstance(value, str):
            try:
                coerced[key] = int(value)
            except ValueError:
                pass
        elif prop_type == "number" and isinstance(value, str):
            try:
                coerced[key] = float(value)
            except ValueError:
                pass
    return coerced


def _parse_schedule_text(schedule_text: str) -> tuple[dict[int, dict[str, Any]], list[dict[str, Any]]]:
    """Parse get_study_schedule output into subjects map and task list."""
    subjects: dict[int, dict[str, Any]] = {}
    tasks: list[dict[str, Any]] = []
    for line in schedule_text.splitlines():
        subj_match = _SUBJECT_RE.match(line)
        if subj_match:
            sid = int(subj_match.group("id"))
            subjects[sid] = {
                "id": sid,
                "name": subj_match.group("name"),
                "exam_date": subj_match.group("exam_date"),
                "priority": subj_match.group("priority"),
            }
            continue
        task_match = _TASK_RE.match(line)
        if task_match:
            tasks.append(
                {
                    "id": int(task_match.group("id")),
                    "subject_id": int(task_match.group("subject_id")),
                    "subject_name": task_match.group("subject_name"),
                    "topic": task_match.group("topic"),
                    "scheduled_date": task_match.group("scheduled_date"),
                    "duration_hours": float(task_match.group("duration_hours")),
                    "status": task_match.group("status"),
                }
            )
    return subjects, tasks


def _call_ollama_chat(
    model_name: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None,
    max_tokens: int = MAX_RESPONSE_TOKENS,
) -> tuple[str, list[dict[str, Any]]]:
    """Invoke ollama.chat with capped output tokens and normalize content/tool calls."""
    kwargs: dict[str, Any] = {
        "model": model_name,
        "messages": messages,
        "options": {"num_predict": max_tokens},
        "keep_alive": "10m",
    }
    if tools:
        kwargs["tools"] = tools
    response = ollama.chat(**kwargs)
    message = response.message if hasattr(response, "message") else response["message"]
    content = (
        getattr(message, "content", None)
        if hasattr(message, "content")
        else message.get("content", "")
    ) or ""
    raw_tool_calls = (
        getattr(message, "tool_calls", None)
        if hasattr(message, "tool_calls")
        else message.get("tool_calls")
    ) or []

    parsed_calls: list[dict[str, Any]] = []
    for idx, call in enumerate(raw_tool_calls):
        fn = getattr(call, "function", None) if hasattr(call, "function") else call.get("function")
        if fn is None:
            continue
        name = getattr(fn, "name", None) if hasattr(fn, "name") else fn.get("name")
        raw_args = getattr(fn, "arguments", None) if hasattr(fn, "arguments") else fn.get("arguments")
        if name:
            parsed_calls.append(
                {
                    "id": f"ollama_call_{idx}",
                    "name": name,
                    "arguments": _parse_arguments(raw_args),
                }
            )
    return content, parsed_calls


def _call_groq_chat(
    api_key: str,
    model_name: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None,
    max_tokens: int = MAX_RESPONSE_TOKENS,
) -> tuple[str, list[dict[str, Any]]]:
    """Invoke Groq chat completions with capped output tokens."""
    client = Groq(api_key=api_key)
    effective_model = (
        DEFAULT_GROQ_MODEL if model_name in ("", "mistral:7b") else model_name
    )
    groq_messages: list[dict[str, Any]] = []
    for msg in messages:
        clean_msg = dict(msg)
        if clean_msg.get("role") == "tool":
            clean_msg.pop("tool_name", None)
        groq_messages.append(clean_msg)

    kwargs: dict[str, Any] = {
        "model": effective_model,
        "messages": groq_messages,
        "max_tokens": max_tokens,
    }
    if tools:
        kwargs["tools"] = tools
        kwargs["tool_choice"] = "auto"

    response = client.chat.completions.create(**kwargs)
    msg = response.choices[0].message
    content = msg.content or ""
    parsed_calls: list[dict[str, Any]] = []
    for idx, call in enumerate(msg.tool_calls or []):
        parsed_calls.append(
            {
                "id": getattr(call, "id", None) or f"groq_call_{idx}",
                "name": call.function.name,
                "arguments": _parse_arguments(call.function.arguments),
            }
        )
    return content, parsed_calls


async def _invoke_llm(
    model_provider: str,
    model_name: str,
    groq_api_key: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None,
    max_tokens: int = MAX_RESPONSE_TOKENS,
) -> tuple[str, list[dict[str, Any]], str]:
    """Call the configured LLM provider with optional Groq fallback."""
    effective_groq_key = (groq_api_key or os.getenv("GROQ_API_KEY", "")).strip()
    provider = (model_provider or "ollama").strip().lower()

    if provider == "groq":
        if not effective_groq_key:
            raise ValueError("Groq provider selected, but no GROQ_API_KEY was provided.")
        content, calls = await asyncio.to_thread(
            _call_groq_chat, effective_groq_key, model_name, messages, tools, max_tokens
        )
        return content, calls, "groq"

    try:
        content, calls = await asyncio.to_thread(
            _call_ollama_chat, model_name, messages, tools, max_tokens
        )
        return content, calls, "ollama"
    except Exception as ollama_err:
        if effective_groq_key:
            content, calls = await asyncio.to_thread(
                _call_groq_chat,
                effective_groq_key,
                DEFAULT_GROQ_MODEL,
                messages,
                tools,
                max_tokens,
            )
            return content, calls, "groq"
        raise RuntimeError(
            f"Ollama call failed ({ollama_err}) and no GROQ_API_KEY fallback is configured."
        ) from ollama_err


def _find_safe_reschedule_date(
    task: dict[str, Any],
    exam_date_str: str,
    daily_hours: dict[str, float],
    today: date,
) -> str | None:
    """Find a valid date <= exam_date (preferring >= today) keeping day total <= 6h."""
    exam_dt = datetime.strptime(exam_date_str, "%Y-%m-%d").date()
    duration = float(task["duration_hours"])
    start_dt = min(today, exam_dt)

    # Search from start_dt up to exam_dt (inclusive) for a slot within the 6h cap.
    cursor = start_dt
    while cursor <= exam_dt:
        cand = cursor.isoformat()
        if cand != task["scheduled_date"]:
            if daily_hours.get(cand, 0.0) + duration <= MAX_DAILY_HOURS:
                return cand
        cursor += timedelta(days=1)

    # If no date from today..exam_dt fits, try earlier dates before today (still <= exam_dt).
    for offset in range(1, 15):
        cand = (start_dt - timedelta(days=offset)).isoformat()
        if cand <= exam_date_str and daily_hours.get(cand, 0.0) + duration <= MAX_DAILY_HOURS:
            return cand

    return None


async def _run_reflection_check(
    mcp_client: Client,
    tool_trace: list[dict[str, Any]],
    cached_schedule_text: str | None = None,
) -> tuple[str, list[str], str]:
    """Verify daily hour caps (<=6h) and exam date bounds, adjusting tasks if needed."""
    if cached_schedule_text is not None:
        schedule_text = cached_schedule_text
    else:
        schedule_res = await mcp_client.call_tool("get_study_schedule", {})
        schedule_text = _extract_tool_result_text(schedule_res)
    subjects, tasks = _parse_schedule_text(schedule_text)

    pending_tasks = [t for t in tasks if t["status"] != "completed"]
    touched_task_ids = {
        entry["arguments"].get("task_id")
        for entry in tool_trace
        if entry["tool"] in ("reschedule_task", "add_study_task")
        and isinstance(entry.get("arguments"), dict)
    }

    # Prioritize checking newly added/rescheduled tasks first if overload occurs.
    ordered_pending = sorted(
        pending_tasks,
        key=lambda t: (t["id"] not in touched_task_ids, t["scheduled_date"], t["id"]),
    )

    daily_hours: dict[str, float] = {}
    for task in pending_tasks:
        day = task["scheduled_date"]
        daily_hours[day] = daily_hours.get(day, 0.0) + float(task["duration_hours"])

    today = date.today()
    adjustments: list[str] = []
    unresolved: list[str] = []

    for task in ordered_pending:
        subj = subjects.get(task["subject_id"])
        exam_date_str = subj["exam_date"] if subj else None
        cur_date = task["scheduled_date"]
        duration = float(task["duration_hours"])

        after_exam = bool(exam_date_str and cur_date > exam_date_str)
        over_limit = daily_hours.get(cur_date, 0.0) > MAX_DAILY_HOURS

        if not after_exam and not over_limit:
            continue

        reason = (
            f"scheduled after exam ({cur_date} > {exam_date_str})"
            if after_exam
            else f"day total {daily_hours[cur_date]:.1f}h exceeds {MAX_DAILY_HOURS:.0f}h limit"
        )

        if not exam_date_str:
            unresolved.append(f"Task #{task['id']} ({reason}); no exam date metadata.")
            continue

        safe_date = _find_safe_reschedule_date(task, exam_date_str, daily_hours, today)
        if safe_date is None:
            unresolved.append(
                f"Task #{task['id']} ('{task['topic']}') flagged ({reason}), "
                f"but no date on or before {exam_date_str} had capacity."
            )
            continue

        res_args = {"task_id": task["id"], "new_date": safe_date}
        res_out = await mcp_client.call_tool("reschedule_task", res_args)
        res_text = _extract_tool_result_text(res_out)
        tool_trace.append(
            {
                "step": "reflection",
                "tool": "reschedule_task",
                "arguments": res_args,
                "result": res_text,
                "is_error": bool(getattr(res_out, "isError", False)),
            }
        )

        daily_hours[cur_date] = max(0.0, daily_hours.get(cur_date, 0.0) - duration)
        daily_hours[safe_date] = daily_hours.get(safe_date, 0.0) + duration
        task["scheduled_date"] = safe_date
        adjustments.append(
            f"Moved Task #{task['id']} ('{task['topic']}') from {cur_date} to {safe_date} ({reason})."
        )

    if adjustments:
        refreshed_res = await mcp_client.call_tool("get_study_schedule", {})
        schedule_text = _extract_tool_result_text(refreshed_res)

    if not adjustments and not unresolved:
        return (
            f"Reflection passed: all {len(pending_tasks)} pending task(s) stay within "
            f"{MAX_DAILY_HOURS:.0f}h/day and on or before each subject's exam date.",
            adjustments,
            schedule_text,
        )

    notes = []
    if adjustments:
        notes.append("Reflection adjusted schedule: " + " ".join(adjustments))
    if unresolved:
        notes.append("Reflection warnings: " + " ".join(unresolved))
    return " ".join(notes), adjustments, schedule_text


async def _run_write_reflection_llm(
    model_provider: str,
    model_name: str,
    groq_api_key: str,
    user_message: str,
    draft_reply: str,
    schedule_text: str,
    deterministic_note: str,
) -> str:
    """Run a concise LLM reflection check after write-tool mutations."""
    reflection_messages = [
        {
            "role": "system",
            "content": (
                "Verify in 1-2 short sentences that the updated schedule meets the user request, "
                "stays <=6h/day, and keeps tasks on or before each exam date."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Request: {user_message}\n"
                f"Draft reply: {draft_reply}\n"
                f"Guardrail check: {deterministic_note}\n"
                f"Updated schedule:\n{schedule_text}"
            ),
        },
    ]
    llm_note, _, _ = await _invoke_llm(
        model_provider=model_provider,
        model_name=model_name,
        groq_api_key=groq_api_key,
        messages=reflection_messages,
        tools=None,
        max_tokens=REFLECTION_MAX_TOKENS,
    )
    return llm_note.strip()


async def _run_study_agent_async(
    user_message: str,
    model_provider: str = "ollama",
    model_name: str = "mistral:7b",
    groq_api_key: str = "",
) -> dict[str, Any]:
    """Execute the MCP discovery, ReAct loop, and Reflection check asynchronously."""
    transport = StdioTransport(
        command=sys.executable,
        args=[str(MCP_SERVER_PATH)],
        cwd=str(PROJECT_DIR),
    )

    tool_trace: list[dict[str, Any]] = []
    async with Client(transport) as mcp_client:
        mcp_tools, overview_contents = await asyncio.gather(
            mcp_client.list_tools(),
            mcp_client.read_resource("study://overview"),
        )
        llm_tools = [_mcp_tool_to_llm_schema(t) for t in mcp_tools]
        tool_schemas = {t["function"]["name"]: t for t in llm_tools}
        overview_text = _extract_resource_text(overview_contents)

        today_str = date.today().isoformat()
        compact_overview = " | ".join(
            line.strip() for line in overview_text.splitlines() if line.strip()
        )
        system_prompt = (
            "You are a Smart Study Planner assistant with MCP tools. "
            f"Today is {today_str}. "
            f"Overview (counts and exam dates only, no task list): {compact_overview}. "
            "You MUST call the appropriate tool (such as get_study_schedule, add_subject, "
            "add_study_task, mark_task_done, or reschedule_task) to answer the user. "
            "Never invent task topics, dates, or IDs, and never schedule >6h/day or past an exam date."
        )

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ]

        final_reply = ""
        active_provider = model_provider
        latest_schedule_text: str | None = None

        for step in range(1, MAX_REACT_STEPS + 1):
            content, tool_calls, active_provider = await _invoke_llm(
                model_provider=active_provider,
                model_name=model_name,
                groq_api_key=groq_api_key,
                messages=messages,
                tools=llm_tools,
                max_tokens=MAX_RESPONSE_TOKENS,
            )

            if not tool_calls:
                final_reply = content.strip()
                break

            assistant_msg: dict[str, Any] = {"role": "assistant", "content": content or ""}
            if active_provider == "groq":
                assistant_msg["tool_calls"] = [
                    {
                        "id": tc["id"],
                        "type": "function",
                        "function": {
                            "name": tc["name"],
                            "arguments": json.dumps(tc["arguments"]),
                        },
                    }
                    for tc in tool_calls
                ]
            else:
                assistant_msg["tool_calls"] = [
                    {
                        "type": "function",
                        "function": {
                            "name": tc["name"],
                            "arguments": tc["arguments"],
                        },
                    }
                    for tc in tool_calls
                ]
            messages.append(assistant_msg)

            for tc in tool_calls:
                tool_name = tc["name"]
                args = _coerce_tool_arguments(tool_name, tc["arguments"], tool_schemas)
                try:
                    result = await mcp_client.call_tool(tool_name, args)
                    result_text = _extract_tool_result_text(result)
                    is_error = bool(getattr(result, "isError", False))
                except Exception as exc:
                    result_text = f"Tool error: {exc}"
                    is_error = True

                if not is_error:
                    if tool_name == "get_study_schedule":
                        latest_schedule_text = result_text
                    elif tool_name in WRITE_TOOLS:
                        latest_schedule_text = None

                tool_trace.append(
                    {
                        "step": step,
                        "tool": tool_name,
                        "arguments": args,
                        "result": result_text,
                        "is_error": is_error,
                    }
                )

                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc["id"],
                        "tool_name": tool_name,
                        "content": result_text,
                    }
                )
        else:
            # Reached MAX_REACT_STEPS while tools were still being called; request final summary.
            content, _, _ = await _invoke_llm(
                model_provider=active_provider,
                model_name=model_name,
                groq_api_key=groq_api_key,
                messages=messages,
                tools=None,
                max_tokens=MAX_RESPONSE_TOKENS,
            )
            final_reply = content.strip()

        has_write_tool = any(
            entry["tool"] in WRITE_TOOLS and not entry.get("is_error")
            for entry in tool_trace
        )

        reflection_note, adjustments, updated_schedule_text = await _run_reflection_check(
            mcp_client,
            tool_trace,
            cached_schedule_text=None if has_write_tool else latest_schedule_text,
        )
        if adjustments:
            adjustment_block = "\n".join(f"- {adj}" for adj in adjustments)
            final_reply = (
                f"{final_reply}\n\n**Schedule Constraint Adjustments:**\n{adjustment_block}"
            ).strip()

        if has_write_tool:
            llm_reflection = await _run_write_reflection_llm(
                model_provider=active_provider,
                model_name=model_name,
                groq_api_key=groq_api_key,
                user_message=user_message,
                draft_reply=final_reply,
                schedule_text=updated_schedule_text,
                deterministic_note=reflection_note,
            )
            if llm_reflection:
                reflection_note = f"{reflection_note} {llm_reflection}".strip()

    return {
        "reply": final_reply,
        "tool_trace": tool_trace,
        "reflection_note": reflection_note,
    }


def run_study_agent(
    user_message: str,
    model_provider: str = "ollama",
    model_name: str = "mistral:7b",
    groq_api_key: str = "",
) -> dict[str, Any]:
    """Run the Smart Study Planner MCP agent synchronously and return reply + traces."""
    return asyncio.run(
        _run_study_agent_async(
            user_message=user_message,
            model_provider=model_provider,
            model_name=model_name,
            groq_api_key=groq_api_key,
        )
    )


if __name__ == "__main__":
    result = run_study_agent("Show me my current study schedule and upcoming exams.")
    print("Reply:\n", result["reply"])
    print("\nTool trace:", json.dumps(result["tool_trace"], indent=2))
    print("\nReflection note:", result["reflection_note"])
