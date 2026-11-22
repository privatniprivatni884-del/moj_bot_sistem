# Usage Guide

Comprehensive guide for using main-flow effectively.

---

## Table of Contents

1. [Getting Started](#getting-started)
2. [Stage Walkthrough](#stage-walkthrough)
3. [TUI Reference](#tui-reference)
4. [CLI Reference](#cli-reference)
5. [Configuration](#configuration)
6. [Worktrees & State](#worktrees--state)
7. [Advanced Topics](#advanced-topics)
8. [Troubleshooting](#troubleshooting)

---

## Getting Started

### Prerequisites

- **Python 3.11+**
- **Git** (repository must be initialized)
- **opencode** in PATH — install with `pipx install opencode`

### Initialize a Project

```bash
# In any git repository
cd my-project
git init  # if not already a repo

# First run - starts Grill stage
main-flow grill "Build a REST API for task management"
```

The tool creates a `.main-flow/` directory for state and configuration.

---

## Stage Walkthrough

### Stage 1: Grill — Interactive Interview

**Purpose:** Build shared vocabulary (GLOSSARY.md) and record architectural decisions (ADRs).

```bash
# CLI mode
main-flow grill "Build a booking system for barbershops" --no-tui

# TUI mode (default)
main-flow grill "Build a booking system for barbershops"
```

**What happens:**
1. LLM asks clarifying questions about domain, constraints, users
2. You answer in natural language
3. Tool generates:
   - `GLOSSARY.md` — domain terms with definitions
   - `docs/adr/0001-*.md` — Architecture Decision Records
   - `.main-flow/grill_transcript.md` — full conversation log

**Gate:** All terms defined, decisions recorded → ready for Spec.

---

### Stage 2: Spec — Specification Synthesis

**Purpose:** Generate detailed SPEC.md from grill output.

```bash
main-flow spec
# or
main-flow spec --no-tui
```

**What happens:**
1. LLM reads GLOSSARY.md and ADRs
2. Synthesizes `SPEC.md` with:
   - Functional requirements
   - Non-functional requirements
   - API contracts
   - Data models
   - Acceptance criteria
3. **Builder check** validates completeness (required sections present)

**Gate:** Builder check passes → ready for Tickets.

---

### Stage 3: Tickets — Task Decomposition

**Purpose:** Break spec into implementable task graph with dependencies.

```bash
main-flow tickets
# or
main-flow tickets --no-tui
```

**What happens:**
1. LLM reads SPEC.md
2. Generates `tickets/task_graph.json` with:
   - Nodes: individual tickets (id, title, description, acceptance criteria)
   - Edges: blocking dependencies (DAG validation)
3. Creates `tickets/` directory with individual ticket files
4. Computes **frontier** — tickets with no unmet dependencies

**Gate:** Acyclic graph, all tickets have acceptance criteria → ready for Implement.

---

### Stage 4: Implement — Parallel Execution

**Purpose:** Run implementer subagents on frontier tickets concurrently.

```bash
# Default 3 parallel subagents
main-flow implement

# Custom parallelism
main-flow implement --parallel 5

# CLI mode (no TUI)
main-flow implement --no-tui --parallel 4
```

**What happens:**
1. Creates **integration branch** (e.g., `main-flow/implement-feature-x`)
2. For each frontier ticket:
   - Creates git worktree
   - Spawns **implementer subagent** (opencode task) with:
     - Ticket context
     - TDD loop: write test → make pass → refactor
     - Access to repo, test/lint commands
   - **Merger subagent** monitors and merges completed tickets
   - Completed tickets unlock dependents (new frontier)
3. Repeats until all tickets done

**Gate:** All tickets merged, tests pass → integration branch ready for review.

---

## TUI Reference

Launch interactive TUI:

```bash
main-flow
# or from any stage
main-flow grill "idea"  # enters TUI at Grill stage
```

### Layout

```
┌─────────────────────────────────────────────────────────────┐
│ main-flow                                    Grill → Spec → Tickets → Implement  │
├─────────────────────────────────────────────────────────────┤
│ STAGES          │ TASK GRAPH                                 │
│ ████ GRILL      │ ● ticket-1 (done)                          │
│ ░░░░ SPEC       │   ↓                                        │
│ ░░░░ TICKETS    │ ● ticket-2 (in progress)                   │
│ ░░░░ IMPLEMENT  │   ↓                                        │
│                 │ ● ticket-3 (blocked)                       │
├─────────────────┼────────────────────────────────────────────┤
│                 │ SUBAGENT LOGS                              │
│                 │ [implementer-2] Running tests...           │
│                 │ [implementer-2] ✓ 12 passed                │
│                 │ [merger] Merged ticket-2                   │
└─────────────────────────────────────────────────────────────┘
```

### Key Bindings

| Key | Action |
|-----|--------|
| `←` / `→` | Navigate between stages |
| `Space` | Advance to next stage (runs stage logic) |
| `p` | Pause/resume current stage |
| `q` | Quit (saves state automatically) |
| `Tab` / `Shift+Tab` | Cycle focus between panels |
| `?` | Show help |

### Stage Indicators

- `████` — Current active stage
- `✓` — Completed stage
- `░░░░` — Pending stage
- `⚠` — Stage has errors/warnings

---

## CLI Reference

### Global Options

```bash
main-flow [OPTIONS] COMMAND [ARGS]...

Options:
  -V, --version       Show version
  --verbose           Show full traceback on errors
  --no-tui            Run in CLI mode (non-interactive)
  --help              Show help
```

### Commands

#### `grill`

```bash
main-flow grill "Your idea here" [OPTIONS]

Arguments:
  idea      Initial problem statement or idea (required)

Options:
  --no-tui     Run in CLI mode
  --verbose    Full traceback on errors
```

#### `spec`

```bash
main-flow spec [OPTIONS]

Options:
  --no-tui     Run in CLI mode
  --verbose    Full traceback on errors
```

#### `tickets`

```bash
main-flow tickets [OPTIONS]

Options:
  --no-tui     Run in CLI mode
  --verbose    Full traceback on errors
```

#### `implement`

```bash
main-flow implement [OPTIONS]

Options:
  -p, --parallel INTEGER   Max parallel subagents (default: 3)
  --no-tui                 Run in CLI mode
  --verbose                Full traceback on errors
```

#### `status`

```bash
main-flow status [OPTIONS]

Options:
  --verbose    Full traceback on errors

Output:
  Stage: SPEC
  Completed: ticket-1, ticket-2
  Frontier: ticket-3, ticket-4
```

#### `resume`

```bash
main-flow resume [OPTIONS]

Options:
  --verbose    Full traceback on errors

Resumes from the last checkpoint in the current stage.
```

#### `clean`

```bash
main-flow clean [OPTIONS]

Options:
  --verbose    Full traceback on errors

Removes all worktrees and clears .main-flow/state.json.
```

---

## Configuration

### Config File Location

`.main-flow/config.toml` in your project root.

### Example Configuration

```toml
# .main-flow/config.toml
parallel_subagents = 5
branch_template = "feature/{stage}-{slug}"
theme = "dark"
test_timeout = 300
merge_strategy = "no-ff"
poll_interval_seconds = 2
base_branch = "main"
```

### Configuration Options

| Option | Type | Default | Description |
|--------|------|---------|-------------|
| `parallel_subagents` | int | 3 | Max concurrent implementer subagents |
| `branch_template` | str | `main-flow/{stage}-{slug}` | Branch naming; vars: `{stage}`, `{slug}`, `{ticket_id}` |
| `theme` | str | `dark` | TUI theme: `dark`, `light`, `auto` |
| `test_timeout` | int | 300 | Seconds before test command times out |
| `merge_strategy` | str | `no-ff` | Git merge: `no-ff`, `ff`, `squash` |
| `poll_interval_seconds` | int | 2 | How often to check subagent completion |
| `base_branch` | str | `main` | Base branch for integration branches |

### Override via Environment

```bash
MAIN_FLOW_PARALLEL=5 main-flow implement
MAIN_FLOW_THEME=light main-flow
```

---

## Worktrees & State

### State Directory Structure

```
.main-flow/
├── state.json          # Current stage, completed tickets, frontier, checkpoints
├── config.toml         # User overrides (optional)
├── grill_transcript.md # Full Grill conversation log
└── checkpoints/        # Named checkpoints for rollback
```

### State File (`state.json`)

```json
{
  "repo_root": "/path/to/project",
  "current_stage": 2,
  "completed_tickets": ["ticket-1", "ticket-2"],
  "frontier": ["ticket-3", "ticket-4"],
  "grill_transcript": "...",
  "spec_path": "SPEC.md",
  "task_graph_path": "tickets/task_graph.json",
  "integration_branch": "main-flow/implement-abc123",
  "checkpoints": {
    "pre-implement": { ... }
  }
}
```

### Worktrees

During Implement stage, worktrees are created at:

```
../main-flow-worktrees/
├── ticket-3/    # Worktree for ticket-3
├── ticket-4/    # Worktree for ticket-4
└── ...
```

Each worktree:
- Is on the integration branch
- Has the ticket's changes
- Runs tests independently

### Cleanup

```bash
# Remove worktrees and state
main-flow clean

# Or manually
rm -rf .main-flow ../main-flow-worktrees
```

---

## Advanced Topics

### Checkpoint & Rollback

During any stage, create a named checkpoint:

```python
# In stage code
state.checkpoint("before-major-change")
```

Rollback from CLI (planned):

```bash
# Future: main-flow rollback checkpoint-name
```

### Custom Branch Templates

Use variables in `branch_template`:

```toml
branch_template = "feature/{stage}-{slug}"
# Creates: feature/grill-booking-system, feature/implement-ticket-3
```

Available variables:
- `{stage}` — current stage name (grill, spec, tickets, implement)
- `{slug}` — sanitized idea/ticket title
- `{ticket_id}` — current ticket ID (implement stage only)
- `{short_hash}` — short git commit hash

### Multi-Language Projects

Auto-detection picks primary language. For polyglot repos, configure manually:

```toml
# .main-flow/config.toml
# Override detected values
# (Currently requires code change; planned: explicit config)
```

### CI/CD Integration

Run in CI for validation:

```yaml
# .github/workflows/main-flow.yml
- name: Validate Spec
  run: |
    main-flow spec --no-tui
    # Check SPEC.md exists and passes builder check
```

---

## Troubleshooting

### "Not a git repository"

```bash
git init
# or
cd /path/to/git/repo
```

### "opencode not found"

```bash
pipx install opencode
# Verify:
opencode --version
```

### "Stage not ready"

```bash
# Check current stage
main-flow status

# Resume from correct stage
main-flow resume
```

### State corrupted

```bash
# Clean and restart
main-flow clean
main-flow grill "your idea"
```

### Worktrees not cleaned up

```bash
# List worktrees
git worktree list

# Remove manually
git worktree remove ../main-flow-worktrees/ticket-3
main-flow clean
```

### Tests timing out

Increase timeout in config:

```toml
test_timeout = 600  # 10 minutes
```

### Subagents failing

Check logs in TUI (Subagent Logs panel) or:

```bash
# Worktree logs
cat ../main-flow-worktrees/ticket-3/.opencode/logs/*.log
```

---

## Tips & Best Practices

1. **Start with a clear idea** — Grill quality depends on initial problem statement
2. **Review GLOSSARY.md and ADRs** before Spec — they drive the specification
3. **Keep tickets small** — Implement stage works best with 1-2 hour tickets
4. **Use `--parallel` wisely** — More subagents = more CPU/memory; start with 3
5. **Commit often** — Each ticket merge creates a commit on integration branch
6. **Review integration branch** before merging to main — final code review step

---

## File Reference

| File | Purpose |
|------|---------|
| `GLOSSARY.md` | Domain vocabulary (Grill output) |
| `docs/adr/NNNN-*.md` | Architecture Decision Records |
| `SPEC.md` | Detailed specification (Spec output) |
| `tickets/task_graph.json` | Task DAG with dependencies |
| `tickets/TICKET-*.md` | Individual ticket details |
| `.main-flow/state.json` | Pipeline state |
| `.main-flow/config.toml` | User configuration |
| `.main-flow/grill_transcript.md` | Full Grill conversation |

---

## Getting Help

- `main-flow --help` — Global help
- `main-flow <command> --help` — Command-specific help
- `main-flow` → press `?` — TUI help
- GitHub Issues: [Report bugs](https://github.com/yourusername/main-flow/issues)