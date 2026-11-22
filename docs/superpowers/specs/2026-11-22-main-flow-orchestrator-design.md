# Main Flow Orchestrator — Design Document

**Date:** 2026-11-22  
**Status:** Draft — pending approval  
**Author:** AI Agent (per brainstorming skill workflow)

---

## 1. Intent & Why

Build a **standalone, globally-installable CLI/TUI tool** (`main-flow`) that guides engineers through the complete "idea → ship" spine used by Matt Pocock's skills:

```
Grill → Spec → Tickets → Implement (TDD + Code Review)
```

**Why this tool:**
- Matt Pocock's skills are excellent but scattered across separate invocations (`/grill-with-docs`, `/to-spec`, `/to-tickets`, `/implement-spec`)
- No single orchestrator ties them together with **validation gates** between stages
- Engineers want one command that runs the full flow with checks at each transition
- Must work in **any git repository** — zero project-specific configuration

---

## 2. Goals, Non-Goals, Anti-Goals

### Goals (Must Have)
| Goal | Description |
|------|-------------|
| **Single binary/command** | `pipx install main-flow` → `main-flow` works immediately |
| **TUI-first experience** | Rich interactive UI (Textual) with live progress, ticket graph visualization, log streaming |
| **Four-stage pipeline** | Grill → Spec → Tickets → Implement, each with validation gates |
| **Git-native** | Reads/writes files in repo (`.main-flow/`, `SPEC.md`, `tickets/`, `GLOSSARY.md`, ADRs) |
| **Subagent orchestration** | Launches implementer subagents via opencode `task` tool (background, concurrent) |
| **Zero config** | Detects issue tracker (GitHub/GitLab/Linear/local), language, test framework automatically |
| **Checkpoint/Resume** | Can pause after any stage, resume later — state persisted in `.main-flow/state.json` |

### Non-Goals (Explicitly Out of Scope)
- **Not a framework** — doesn't impose project structure, only creates flow artifacts
- **Not a CI/CD tool** — doesn't run pipelines, only orchestrates local development flow
- **Not a replacement for opencode/Claude Code** — uses them as execution backend
- **No cloud component** — fully local, no server, no telemetry

### Anti-Goals (Failure Modes to Avoid)
| Anti-Goal | Prevention |
|-----------|------------|
| "Works only in my repo" | Test against 3+ unrelated repos during development |
| "Requires manual setup per project" | Auto-detect everything; config only for overrides |
| "Fragile subagent communication" | Use file-based context pointers (spec path, ticket IDs), not stdin/stdout |
| "TUI breaks in SSH/CI" | Fallback to CLI mode (`--no-tui`) with same functionality |

---

## 3. Constraints

| Constraint | Impact |
|------------|--------|
| **Python 3.11+** | Target modern Python; Textual requires 3.11+ |
| **pipx distribution** | Must be pure Python package with `pyproject.toml` entry point |
| **Textual TUI** | Terminal must support 256 colors; fallback to rich CLI |
| **opencode as backend** | Subagent spawning via `opencode task` CLI; assumes opencode installed |
| **Git required** | Operates on git repos; fails gracefully outside repo |
| **Cross-platform** | Linux/macOS/Windows (via pipx) |

---

## 4. Approaches Considered

| Approach | Trade-offs | Verdict |
|----------|------------|---------|
| **A) Python + Textual (TUI)** | ✅ Native Python, rich TUI, pipx-native, shares ecosystem with moj_bot_sistem<br>❌ Heavier than Go binary | **CHOSEN** |
| **B) Node + Ink** | ✅ Matches Matt Pocock stack, npm distribution<br>❌ Node dependency, less native subagent integration | Rejected |
| **C) Go + Bubble Tea** | ✅ Single binary, fast, excellent TUI<br>❌ Harder opencode integration, separate toolchain | Rejected |
| **D) Pure CLI (no TUI)** | ✅ Simpler, works everywhere<br>❌ Poor UX for ticket graph visualization, live logs | Rejected — TUI is core value |

**Why A wins:** The TUI is the differentiator — visualizing the task graph, streaming subagent logs, interactive ticket selection. Textual makes this practical in Python. pipx distribution is zero-friction for Python users.

---

## 5. Chosen Approach — Detailed Design

### 5.1 Architecture Overview

```
┌─────────────────────────────────────────────────────────────┐
│                      main-flow (TUI)                        │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐    │
│  │  GRILL   │──│  SPEC    │──│ TICKETS  │──│ IMPLEMENT│    │
│  └──────────┘  └──────────┘  └──────────┘  └──────────┘    │
│       │            │            │            │               │
│       ▼            ▼            ▼            ▼               │
│  ┌─────────────────────────────────────────────────────┐    │
│  │              VALIDATION GATES                       │    │
│  │  • Glossary complete?  • Spec consistent?           │    │
│  │  • Graph acyclic?      • Tests pass? Review clean?  │    │
│  └─────────────────────────────────────────────────────┘    │
│                              │                               │
│                              ▼                               │
│  ┌─────────────────────────────────────────────────────┐    │
│  │           SUBAGENT ORCHESTRATOR                     │    │
│  │  • Spawns implementer subagents (opencode task)     │    │
│  │  • Manages worktrees (git worktree per ticket)      │    │
│  │  • Merges via merger subagent                       │    │
│  │  • Streams logs to TUI panels                       │    │
│  └─────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────┘
```

### 5.2 Stage Details

#### Stage 1: GRILL (Interview + Domain Model)
- **Input:** User's raw idea (text or voice-to-text)
- **Process:** Interactive grilling session (questions → answers)
- **Output:** 
  - `GLOSSARY.md` — shared vocabulary (terms, definitions, aliases)
  - `docs/adr/YYYY-MM-DD-<topic>.md` — Architectural Decision Records
  - `.main-flow/grill-transcript.md` — full Q&A log
- **Gate:** All critical terms defined? No unresolved "TBD" in glossary?

#### Stage 2: SPEC (Specification Synthesis)
- **Input:** Grill transcript + GLOSSARY + ADRs
- **Process:** LLM synthesizes `SPEC.md` (Markdown)
- **Output:** `SPEC.md` with sections: Intent, Goals, Non-Goals, Constraints, Approaches, Data Model, API, UI/UX, Risks
- **Gate:** Spec passes "builder check" (subagent reviews for completeness, consistency with glossary)

#### Stage 3: TICKETS (Task Graph Decomposition)
- **Input:** `SPEC.md`
- **Process:** LLM breaks spec into tickets with blocking edges (task graph)
- **Output:** 
  - `tickets/` directory with one `.md` file per ticket
  - `.main-flow/task-graph.json` — adjacency list for visualization
- **Gate:** Graph is acyclic? Every ticket has acceptance criteria? Frontier (ready tickets) non-empty?

#### Stage 4: IMPLEMENT (Parallel Execution)
- **Input:** Task graph, frontier tickets
- **Process:**
  1. Create integration branch (`main-flow/integrate-<spec-slug>`)
  2. For each frontier ticket: spawn **implementer subagent** in own git worktree
  3. Each subagent: TDD loop (write failing test → make pass → refactor) → calls `code-review` skill
  4. **Merger subagent** merges completed tickets to integration branch
  5. Repeat until graph complete
  6. Final `code-review` on integration branch
  7. Create PR or merge to `dev`
- **Gate:** All tests pass? Code review clean? No merge conflicts?

### 5.3 State Persistence (`.main-flow/`)

```
.main-flow/
├── state.json              # Current stage, completed tickets, config
├── grill-transcript.md     # Full Q&A from grill stage
├── task-graph.json         # Ticket graph (nodes + edges)
├── spec.md                 # Copy of SPEC.md for reference
├── subagent-logs/          # Per-subagent log files (streamed to TUI)
│   ├── ticket-001.log
│   └── ticket-002.log
└── worktrees/              # Git worktree paths (cleanup on exit)
```

### 5.4 TUI Layout (Textual)

```
┌────────────────────────────────────────────────────────────┐
│ main-flow  │  Stage: TICKETS  │  Repo: my-project  │  ↑ ↓  │
├────────────┬──────────────────────────────────────────────┤
│            │                                              │
│  STAGES    │  TASK GRAPH (Tree View)                      │
│  ✓ GRILL   │  ┌ ticket-001 "Setup DB" [READY]             │
│  ✓ SPEC    │  │  └─ ticket-003 "Migrations" [BLOCKED]     │
│  ▸ TICKETS │  └ ticket-002 "API Layer" [READY]            │
│  ○ IMPL    │                                              │
│            │  [Enter] View ticket  [Space] Start frontier  │
├────────────┼──────────────────────────────────────────────┤
│            │  SUBAGENT LOGS (Live Tail)                   │
│  LOGS      │  █ ticket-001: Running test_user_model...    │
│            │  █ ticket-001: PASS 3/3                      │
│            │  █ ticket-002: Writing test_auth...          │
└────────────┴──────────────────────────────────────────────┘
```

**Key bindings:**
- `←/→` or `Tab` — switch focus between panels
- `Enter` — drill into ticket/detail
- `Space` — start/continue implementation
- `p` — pause/resume
- `q` — quit (saves state)
- `?` — help overlay

### 5.5 CLI Fallback (`--no-tui`)

```bash
main-flow grill "Build a booking system for barbershops"
main-flow spec
main-flow tickets
main-flow implement --parallel 3
main-flow status          # Shows current stage, frontier
main-flow resume          # Continues from last checkpoint
```

---

## 6. Subagent Integration (Critical)

### Implementer Subagent Prompt Template
```markdown
You are an implementer subagent for ticket: {ticket_id}

SPEC: {spec_path}
TICKET: {ticket_path}
GLOSSARY: {glossary_path}
REPO: {repo_root}

Instructions:
1. Create git worktree at {worktree_path}
2. Run TDD: write failing test → make pass → refactor
3. Call code-review skill when done
4. Output: commit SHA, test results, review verdict
5. Exit — merger subagent will handle merge
```

### Merger Subagent
- Monitors implementer completion (file-based signal: `.main-flow/done/{ticket_id}.json`)
- Merges to integration branch with `--no-ff`
- Updates task graph, unlocks newly-ready tickets
- Spawns next wave of implementers

### Context Pointers (Not Duplication)
Subagents receive **paths**, not content:
- `SPEC.md` path → subagent reads it
- `tickets/TICKET-001.md` path → subagent reads it
- `GLOSSARY.md` path → subagent reads it

This keeps context windows small and avoids staleness.

---

## 7. Auto-Detection (Zero Config)

| Detected | Method |
|----------|--------|
| **Issue tracker** | `.github/`, `.gitlab/`, `linear.toml` → fallback: local `tickets/` |
| **Language** | `pyproject.toml` / `package.json` / `go.mod` / `Cargo.toml` |
| **Test framework** | `pytest` / `jest` / `go test` / `cargo test` |
| **Lint/typecheck** | `ruff`/`mypy` / `eslint`/`tsc` / `golangci-lint` / `clippy` |
| **opencode** | `which opencode` or `opencode --version` |

User can override via `.main-flow/config.toml` (created on first run if needed).

---

## 8. Distribution & Installation

### Package Structure
```
main-flow/
├── pyproject.toml          # build-system, dependencies, entry-points
├── src/main_flow/
│   ├── __init__.py
│   ├── __main__.py         # CLI entry (Typer)
│   ├── tui/
│   │   ├── __init__.py
│   │   ├── app.py          # Textual App
│   │   ├── screens/        # One per stage
│   │   ├── widgets/        # TaskGraph, LogTail, StageBar
│   │   └── styles.tcss     # Textual CSS
│   ├── stages/
│   │   ├── grill.py
│   │   ├── spec.py
│   │   ├── tickets.py
│   │   └── implement.py
│   ├── orchestrator/
│   │   ├── subagent.py     # Spawns/manages opencode tasks
│   │   ├── worktree.py     # Git worktree management
│   │   └── merger.py       # Merge coordination
│   ├── state.py            # State persistence
│   ├── detect.py           # Auto-detection
│   └── utils.py
├── tests/
└── README.md
```

### Install Commands
```bash
# Recommended
pipx install git+https://github.com/<user>/main-flow

# Or from PyPI (after publish)
pipx install main-flow

# Development
git clone ... && cd main-flow && pipx install -e .
```

### Entry Points
```toml
[project.scripts]
main-flow = "main_flow.__main__:app"
```

---

## 9. What's Left to the Builder

| Decision | Default | Builder Can Override |
|----------|---------|---------------------|
| **Color theme** | Textual default (dark) | `--theme` / config |
| **Max parallel subagents** | 3 | `--parallel N` |
| **Test command** | Auto-detected | `test_command` in config |
| **Branch naming** | `main-flow/{stage}-{slug}` | `branch_template` in config |
| **Issue tracker** | Auto-detected | `tracker` in config |
| **opencode path** | `opencode` in PATH | `opencode_bin` in config |

---

## 10. Risks & Mitigations

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| Textual TUI breaks in some terminals | Medium | High | `--no-tui` fallback; test in CI on multiple TERM values |
| opencode `task` tool changes API | Low | High | Pin opencode version; abstraction layer in `subagent.py` |
| Git worktree cleanup on crash | Medium | Medium | `atexit` handler + `main-flow clean` command |
| Subagent context too large | Medium | Medium | Strict context pointers; enforce < 50KB per ticket |
| Windows path length limits | Low | Medium | Use short worktree paths (`.main-flow/wt/001`) |

---

## 11. Milestones (Implementation Plan)

| Milestone | Deliverable |
|-----------|-------------|
| **M1: Skeleton** | `pipx install` works, `main-flow --help`, TUI launches with stage bar |
| **M2: Grill Stage** | Interactive grilling → writes `GLOSSARY.md`, ADRs, transcript |
| **M3: Spec Stage** | LLM synthesizes `SPEC.md` from grill output; builder check subagent |
| **M4: Tickets Stage** | Task graph generation + TUI visualization; acyclic validation |
| **M5: Implement Orchestration** | Subagent spawning, worktrees, merger, live log streaming |
| **M6: Gates & Resume** | Validation gates between stages; checkpoint/resume |
| **M7: Polish** | CLI fallback, config, docs, cross-repo testing, PyPI publish |

---

## 12. Approval Request

**Please review and approve this design.** Key decisions to confirm:

1. **Python + Textual + pipx** — confirmed?
2. **Four-stage pipeline** (Grill/Spec/Tickets/Implement) — complete?
3. **Subagent via opencode `task`** — correct backend?
4. **State in `.main-flow/`** — acceptable location?
5. **TUI layout** — matches mental model?
6. **Milestones** — logical order?

Once approved, I'll invoke `writing-plans` to create the implementation plan.