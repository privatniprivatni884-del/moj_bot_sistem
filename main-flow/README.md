# main-flow

Orchestrates the **Grill → Spec → Tickets → Implement** pipeline with validation gates, parallel subagents, and checkpoint/resume.

## Installation

```bash
pipx install git+https://github.com/yourusername/main-flow
# or after PyPI publish:
pipx install main-flow
```

## Quick Start

```bash
cd my-project          # Any git repository
main-flow grill "Build a booking system for barbershops"
main-flow spec
main-flow tickets
main-flow implement
```

## Commands

| Command | Stage | Description |
|---------|-------|-------------|
| `grill "idea"` | 1 | Interactive interview → GLOSSARY.md + ADRs |
| `spec` | 2 | Synthesize SPEC.md from grill output |
| `tickets` | 3 | Decompose spec into task graph |
| `implement` | 4 | Run parallel subagents on frontier |
| `status` | - | Show current stage, completed, frontier |
| `resume` | - | Resume from last checkpoint |
| `clean` | - | Remove worktrees and state |

## TUI Mode (Default)

Launch without arguments for interactive TUI:

```bash
main-flow
```

**Keys:**
- `←/→` — Navigate stages
- `Space` — Advance stage
- `p` — Pause/resume
- `q` — Quit (saves state)

## CLI Mode

```bash
main-flow grill "idea" --no-tui
main-flow implement --parallel 5 --no-tui
```

## Configuration

Create `.main-flow/config.toml`:

```toml
parallel_subagents = 5
branch_template = "feature/{slug}"
theme = "dark"
test_timeout = 300
merge_strategy = "no-ff"
```

### Configuration Options

| Option | Default | Description |
|--------|---------|-------------|
| `parallel_subagents` | 3 | Max concurrent implementer subagents |
| `branch_template` | `main-flow/{stage}-{slug}` | Git branch naming pattern |
| `theme` | `dark` | TUI theme: `dark`, `light`, `auto` |
| `test_timeout` | 300 | Seconds before test timeout |
| `merge_strategy` | `no-ff` | Git merge strategy: `no-ff`, `ff`, `squash` |
| `poll_interval_seconds` | 2 | Subagent completion check interval |
| `base_branch` | `main` | Base branch for integration branches |

## Auto-Detection

Zero config required. Detects:

- **Issue tracker**: GitHub (`.github/`), GitLab (`.gitlab/`), Linear (`linear.toml`), else local
- **Language**: Python (`pyproject.toml`), JavaScript (`package.json`), Go (`go.mod`), Rust (`Cargo.toml`)
- **Test/lint commands** per language
- **opencode** binary in PATH

## How It Works

1. **Grill** — LLM interviews you, builds shared vocabulary (GLOSSARY.md) and records decisions (ADRs)
2. **Spec** — LLM synthesizes detailed SPEC.md; builder check validates completeness
3. **Tickets** — LLM decomposes spec into task graph with blocking edges; validates acyclic
4. **Implement** — For each frontier ticket:
   - Creates git worktree on integration branch
   - Spawns implementer subagent (opencode task) with TDD loop
   - Merger subagent merges completed tickets
   - Unlocks dependent tickets
5. **Final review** — Code review on integration branch, then PR/merge

## Requirements

- Python 3.11+
- Git
- opencode in PATH (`pipx install opencode`)

## Development

```bash
git clone https://github.com/yourusername/main-flow
cd main-flow
pipx install -e .
```

Run tests:
```bash
pytest
```

## License

MIT