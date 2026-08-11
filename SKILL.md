---
name: doc-driven-agent-automation
description: "Codebase-level skill (reference implementation + guide) for building and maintaining high-speed, doc-driven, agent-native automation systems. Use when working inside this repository as a template, or when designing or extending a system that combines (1) a Rust/Axum MCP control plane with cron scheduling and process supervision, (2) a Flask glue layer exposing each business action as one atomic local HTTP endpoint, (3) RPA (ShadowBot) collectors, (4) SQLite and Excel ZIP/XML data contracts, (5) per-step failure boundaries with agent-supervised fallback and health checks, and (6) documentation kept in sync as the single source of truth. Triggers: replicating this three-day delivery paradigm, adding a service, task, or route to this repo, troubleshooting a scheduled pipeline step, or onboarding an agent to operate this codebase."
---

# Doc-Driven Agent Automation (CodeBase Skill)

This repository is a runnable, desensitized reference for the "one person + multiple agents,
deliver in three days" paradigm. Use it either as a **template** for a new system or as a
**map** when working inside this codebase. All detailed contracts live in `document/`; this
file only explains how to use the repo.

## 1. Understand the layers first

| Layer | Where | Responsibility | Must NOT do |
| --- | --- | --- | --- |
| Control plane | `mcp-server/` (Rust/Axum) | MCP tools, in-memory task table, cron scheduler, Flask supervisor | touch Excel/browser directly |
| Glue layer | `server.py` (Flask) | one atomic HTTP endpoint per business action | persist scheduling state |
| Domain layer | `crawlers/`, `JD_report/` | download, store, build report, screenshot, deliver | decide cron time or cross-layer routing |
| Data layer | `data/` | raw files, SQLite, reports, logs | store credentials or tracked configs |
| Launcher | `start_unattended.bat` | build Rust, load env, restart on exit, mirror logs | change OS power policy / manage login state |

Read `document/architecture.md` and `document/project-overview.md` before touching code.

## 2. Navigate by contract, not by reading everything

| Question | Read |
| --- | --- |
| What does each directory do / where to start | `document/project-overview.md` |
| Who calls whom, cron times, layers | `document/architecture.md` |
| How to start, health-check, recover | `document/runbook.md` |
| Each endpoint: method, path, fields, errors | `document/api-reference.md` |
| File naming, SQLite keys, Excel contracts | `document/data-contracts.md` |
| The daily pipeline inputs/outputs and failure rules | `document/jd-report-pipeline.md` |
| RPA/browser/login boundaries | `document/automation.md`, `document/login-and-technical-debt.md` |
| Doc-sync and change rules (mandatory) | `document/agent-guide.md` |

## 3. Mandatory working rules

- **Doc-sync is part of the change.** Any code/config/data/behavior change must update the
  corresponding `document/*.md` in the same commit; a change without doc sync is incomplete.
- **One step, one boundary.** Never blindly re-run the whole pipeline. Find the last failed
  step from `data/logs/*.log` and re-run only that step and its downstream steps.
- **Never fabricate success.** Missing source data, missing previous-day sales, or missing
  screenshot must fail loudly; do not build a "looks successful" report from empty data.
- **Never hand-edit business money in SQLite.** Fix collection and re-ingest; record audit info
  when a manual fallback is required (`/api/jzt/manual-cost-roi`).
- **Treat selectors/formulas/file names as contracts.** `data-contracts.md` and the ShadowBot
  projects define them; validate after any change instead of guessing.

## 4. How to replicate this paradigm for a new system

1. **Define the daily/scheduled goal and the verifiable artifacts** for each step
   (a file exists, a JSON has fields, a DB row is unique, a PNG is non-empty).
2. **Split the pipeline into atomic actions** and expose each as one Flask endpoint
   (`server.py`); register each in the Rust service table (`mcp-server/src/services.rs`).
3. **Add the control-plane wiring**: a `daily-report`-style composite service in
   `mcp-server/src/daily_business.rs`, a cron entry in the scheduler, and a health check.
4. **Write the contracts first**: `document/api-reference.md`, `document/data-contracts.md`,
   `document/jd-report-pipeline.md`, `document/runbook.md` — then implement against them.
5. **Add per-step recovery**: idempotent ingestion (SHA-256), unique keys, atomic file
   replacement, and failure boundaries so an agent can supervise and resume.
6. **Keep the docs in sync and let the agent read them.** The docs are the prompt.

## 5. Adding a service/task/route checklist

- [ ] `server.py`: add the endpoint; return `{ok:true,...}` or `{ok:false,error}`.
- [ ] `mcp-server/src/services.rs`: register the service spec.
- [ ] `mcp-server/src/scheduler.rs` (if scheduled): add the cron task.
- [ ] Update `document/api-reference.md`, `document/mcp-server.md`, and
      `document/architecture.md` as applicable.
- [ ] Add success criteria / timeout / retry / no-repeat side effects to the docs.
- [ ] Validate: `python -m py_compile server.py crawlers\*.py JD_report\*.py`,
      `cargo check` in `mcp-server/`, and the corresponding health/API endpoint.

## 6. Troubleshooting a failed scheduled run

1. Read `data/logs/mcp_console.log` and `data/logs/flask_server.log`; identify the last failed step.
2. Check health: `http://127.0.0.1:8800/health` and `http://127.0.0.1:8799/api/health`.
3. Re-run only the failed step via its Flask endpoint or `run_service` MCP tool.
4. Never re-download/re-send/re-build what already succeeded; verify artifacts exist first.
5. If data is missing or wrong, fix collection or use the documented manual fallback; do not
   fabricate values.
