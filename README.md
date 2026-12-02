# CramGuard — Adaptive Exam & Study Workload Agent

An interactive AI study planning assistant that combines a **Streamlit** dashboard and chat interface, a **ReAct + Reflection Python agent**, a **FastMCP (stdio) server**, and a local **SQLite** database (`study_planner.db`).

## Architecture

```text
Streamlit UI (app.py)
   │
   ▼  calls run_study_agent(...)
Python Agent — ReAct + Reflection (agent.py)
   │  • Discovers tools & study://overview via fastmcp.Client
   │  • Runs up to 5 ReAct tool-calling steps (Ollama / Groq)
   │  • Runs Reflection check (<= 6h/day, <= exam_date)
   ▼  JSON-RPC over stdio
FastMCP Server (mcp_server.py)
   │  • Tools: add_subject, add_study_task, get_study_schedule,
   │           mark_task_done, reschedule_task
   │  • Resource: study://overview
   ▼  Python sqlite3 helpers
SQLite Database (database.py → study_planner.db)
   └─ Tables: subjects, tasks, study_logs
```

## Project Files

- `database.py` — SQLite schema (`subjects`, `tasks`, `study_logs`), CRUD helpers, and `seed_sample_data()`.
- `mcp_server.py` — FastMCP stdio server exposing 5 study-planner tools and the `study://overview` resource (logs written strictly to `sys.stderr`).
- `agent.py` — MCP client implementing `run_study_agent(...)` with Ollama (`mistral:7b` default) or optional Groq (`GROQ_API_KEY`) fallback, a 5-step ReAct loop, and a Reflection constraint verifier.
- `app.py` — Wide-layout dark-theme Streamlit UI with sidebar model controls, quick-action buttons, a live SQLite dashboard, and an agent chat panel with expandable MCP tool & reflection traces.
- `requirements.txt` — Python dependencies (`fastmcp`, `mcp`, `ollama`, `groq`, `streamlit`, `pydantic`).

## Setup & Running

1. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

2. **Ensure a local LLM is ready (Ollama)**:
   ```bash
   ollama pull mistral:7b
   ```
   *(Optional: You can switch to **Groq (Cloud API)** in the sidebar and enter your `GROQ_API_KEY` instead of using local Ollama.)*

3. **Run the Streamlit app**:
   ```bash
   streamlit run app.py
   ```

4. Open the local URL shown in your terminal (by default `http://localhost:8501`).
