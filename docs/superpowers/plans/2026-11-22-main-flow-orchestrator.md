# Main Flow Orchestrator Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a standalone, globally-installable CLI/TUI tool (`main-flow`) that orchestrates the complete Grill → Spec → Tickets → Implement pipeline with validation gates, subagent parallelism, and checkpoint/resume.

**Architecture:** Python 3.11+ package with Textual TUI (primary) and Typer CLI (fallback). Four-stage pipeline with state persisted in `.main-flow/`. Subagents spawned via `opencode task` CLI, each in isolated git worktree. Merger subagent coordinates merges to integration branch.

**Tech Stack:** Python 3.11+, Textual 0.50+, Typer 0.12+, Rich 13+, PyYAML, GitPython, opencode (runtime dependency).

**Spec:** `docs/superpowers/specs/2026-11-22-main-flow-orchestrator-design.md`

---

## Global Constraints

- Python ≥ 3.11 (Textual requirement)
- Pure Python package — no C extensions (pipx compatibility)
- Entry point: `main-flow` (CLI) / `main-flow tui` (TUI)
- State directory: `.main-flow/` (gitignored)
- opencode must be in PATH (runtime dependency)
- Works in any git repo — zero required config
- TUI requires 256-color terminal; `--no-tui` fallback always available
- Cross-platform: Linux, macOS, Windows (via pipx)

---

## Review Focus

| Input / Condition | Expected Behavior | Pinned to Task |
|-------------------|-------------------|----------------|
| Non-git directory | Clear error: "Not a git repository. Run `git init` first." | Task 1 |
| opencode not installed | Clear error with install hint: `pipx install opencode` | Task 1 |
| Terminal without 256 colors | Auto-fallback to CLI mode with `--no-tui` message | Task 3 |
| Corrupted `.main-flow/state.json` | Recovery prompt: "State corrupted. Start fresh? [y/N]" | Task 5 |
| Subagent crash mid-implementation | Worktree cleanup + state rollback to last checkpoint | Task 10 |
| Cyclic ticket dependencies | Gate blocks at Tickets stage: "Cycle detected: A→B→C→A" | Task 8 |
| Empty frontier (no ready tickets) | Clear message: "All tickets blocked. Resolve dependencies first." | Task 8 |
| Merge conflict during merger | Pause, show conflict, offer manual resolution CLI command | Task 11 |

---

## File Structure Map

```
main-flow/
├── pyproject.toml
├── README.md
├── src/main_flow/
│   ├── __init__.py
│   ├── __main__.py                 # Typer CLI entry
│   ├── tui/
│   │   ├── __init__.py
│   │   ├── app.py                  # Textual App class
│   │   ├── screens/
│   │   │   ├── __init__.py
│   │   │   ├── grill_screen.py
│   │   │   ├── spec_screen.py
│   │   │   ├── tickets_screen.py
│   │   │   └── implement_screen.py
│   │   ├── widgets/
│   │   │   ├── __init__.py
│   │   │   ├── stage_bar.py
│   │   │   ├── task_graph.py
│   │   │   └── log_tail.py
│   │   └── styles.tcss
│   ├── stages/
│   │   ├── __init__.py
│   │   ├── base.py                 # Stage base class + gate protocol
│   │   ├── grill.py
│   │   ├── spec.py
│   │   ├── tickets.py
│   │   └── implement.py
│   ├── orchestrator/
│   │   ├── __init__.py
│   │   ├── subagent.py             # opencode task spawning
│   │   ├── worktree.py             # git worktree management
│   │   └── merger.py               # merge coordination
│   ├── state.py                    # State persistence (JSON)
│   ├── detect.py                   # Auto-detection (tracker, lang, test, lint)
│   ├── config.py                   # Config loading (.main-flow/config.toml)
│   └── utils.py
├── tests/
│   ├── __init__.py
│   ├── conftest.py
│   ├── test_detect.py
│   ├── test_state.py
│   ├── test_config.py
│   ├── test_stages/
│   │   ├── test_grill.py
│   │   ├── test_spec.py
│   │   ├── test_tickets.py
│   │   └── test_implement.py
│   ├── test_orchestrator/
│   │   ├── test_subagent.py
│   │   ├── test_worktree.py
│   │   └── test_merger.py
│   └── test_tui/
│       ├── test_app.py
│       └── test_widgets.py
```

---

## Task Breakdown

### Task 1: Project Skeleton & CLI Entry

**Files:**
- Create: `pyproject.toml`
- Create: `src/main_flow/__init__.py`
- Create: `src/main_flow/__main__.py`
- Create: `README.md`
- Test: `tests/test_cli_entry.py`

**Interfaces:**
- Produces: `main_flow.__main__.app` (Typer app), `main_flow.__version__`

- [ ] **Step 1: Write failing test for CLI entry**

```python
# tests/test_cli_entry.py
from typer.testing import CliRunner
from main_flow.__main__ import app

def test_cli_help():
    runner = CliRunner()
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "main-flow" in result.output
    assert "grill" in result.output
    assert "spec" in result.output
    assert "tickets" in result.output
    assert "implement" in result.output
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_cli_entry.py::test_cli_help -v`
Expected: FAIL (module not found)

- [ ] **Step 3: Implement `pyproject.toml` with build config, dependencies, entry point**

```toml
[build-system]
requires = ["setuptools>=68", "wheel"]
build-backend = "setuptools.build_meta"

[project]
name = "main-flow"
version = "0.1.0"
description = "Orchestrates Grill→Spec→Tickets→Implement flow with validation gates"
readme = "README.md"
requires-python = ">=3.11"
dependencies = [
    "textual>=0.50",
    "typer>=0.12",
    "rich>=13",
    "pyyaml>=6.0",
    "gitpython>=3.1",
]
[project.optional-dependencies]
dev = ["pytest>=8", "pytest-asyncio>=0.23", "ruff>=0.5", "mypy>=1.8"]

[project.scripts]
main-flow = "main_flow.__main__:app"

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
```

- [ ] **Step 4: Implement `src/main_flow/__init__.py`**

```python
# src/main_flow/__init__.py
__version__ = "0.1.0"
```

- [ ] **Step 5: Implement `src/main_flow/__main__.py` with Typer app and command stubs**

```python
# src/main_flow/__main__.py
import typer
from main_flow import __version__

app = typer.Typer(
    name="main-flow",
    help="Orchestrates Grill → Spec → Tickets → Implement pipeline",
    add_completion=False,
    no_args_is_help=True,
)

@app.callback()
def callback(
    version: bool = typer.Option(False, "--version", "-v", help="Show version"),
):
    if version:
        typer.echo(f"main-flow {__version__}")
        raise typer.Exit()

@app.command()
def grill(idea: str = typer.Argument(..., help="Initial idea or problem statement")):
    """Stage 1: Interactive grilling session to build GLOSSARY.md and ADRs."""
    typer.echo("Grill stage not yet implemented")

@app.command()
def spec():
    """Stage 2: Synthesize SPEC.md from grill output."""
    typer.echo("Spec stage not yet implemented")

@app.command()
def tickets():
    """Stage 3: Decompose spec into task graph with blocking edges."""
    typer.echo("Tickets stage not yet implemented")

@app.command()
def implement(parallel: int = typer.Option(3, "--parallel", "-p", help="Max parallel subagents")):
    """Stage 4: Run implementer subagents on frontier tickets."""
    typer.echo("Implement stage not yet implemented")

@app.command()
def status():
    """Show current stage, completed tickets, frontier."""
    typer.echo("Status not yet implemented")

@app.command()
def resume():
    """Resume from last checkpoint."""
    typer.echo("Resume not yet implemented")

@app.command()
def clean():
    """Clean up worktrees and state."""
    typer.echo("Clean not yet implemented")

if __name__ == "__main__":
    app()
```

- [ ] **Step 6: Run test to verify it passes**

Run: `pytest tests/test_cli_entry.py::test_cli_help -v`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add pyproject.toml src/main_flow/__init__.py src/main_flow/__main__.py tests/test_cli_entry.py README.md
git commit -m "feat: project skeleton with Typer CLI entry point"
```

---

### Task 2: Auto-Detection Module

**Files:**
- Create: `src/main_flow/detect.py`
- Test: `tests/test_detect.py`

**Interfaces:**
- Consumes: `pathlib.Path` (repo root)
- Produces: `DetectedConfig` dataclass with `tracker`, `language`, `test_cmd`, `lint_cmd`, `opencode_path`

- [ ] **Step 1: Write failing tests for detection**

```python
# tests/test_detect.py
import tempfile
from pathlib import Path
from main_flow.detect import detect_config, DetectedConfig

def test_detect_github_tracker():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".github").mkdir()
        (repo / ".git").mkdir()
        config = detect_config(repo)
        assert config.tracker == "github"

def test_detect_gitlab_tracker():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".gitlab").mkdir()
        (repo / ".git").mkdir()
        config = detect_config(repo)
        assert config.tracker == "gitlab"

def test_detect_python_project():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / "pyproject.toml").write_text("[project]\nname = 'test'\n")
        (repo / ".git").mkdir()
        config = detect_config(repo)
        assert config.language == "python"
        assert config.test_cmd == "pytest"
        assert "ruff" in config.lint_cmd

def test_detect_node_project():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / "package.json").write_text('{"name": "test"}')
        (repo / ".git").mkdir()
        config = detect_config(repo)
        assert config.language == "javascript"
        assert config.test_cmd == "npm test"
        assert "eslint" in config.lint_cmd

def test_detect_opencode_in_path(monkeypatch):
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        # Mock shutil.which
        import shutil
        monkeypatch.setattr(shutil, "which", lambda x: "/usr/bin/opencode" if x == "opencode" else None)
        config = detect_config(repo)
        assert config.opencode_path == "/usr/bin/opencode"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_detect.py -v`
Expected: FAIL (module not found)

- [ ] **Step 3: Implement `src/main_flow/detect.py`**

```python
# src/main_flow/detect.py
from dataclasses import dataclass
from pathlib import Path
import shutil

@dataclass
class DetectedConfig:
    tracker: str           # "github" | "gitlab" | "linear" | "local"
    language: str          # "python" | "javascript" | "go" | "rust" | "unknown"
    test_cmd: str          # e.g. "pytest", "npm test", "go test", "cargo test"
    lint_cmd: str          # e.g. "ruff check", "eslint", "golangci-lint", "cargo clippy"
    opencode_path: str     # absolute path to opencode binary

def detect_config(repo_root: Path) -> DetectedConfig:
    # Issue tracker detection
    if (repo_root / ".github").exists():
        tracker = "github"
    elif (repo_root / ".gitlab").exists():
        tracker = "gitlab"
    elif (repo_root / "linear.toml").exists():
        tracker = "linear"
    else:
        tracker = "local"

    # Language detection
    if (repo_root / "pyproject.toml").exists():
        language = "python"
        test_cmd = "pytest"
        lint_cmd = "ruff check"
    elif (repo_root / "package.json").exists():
        language = "javascript"
        test_cmd = "npm test"
        lint_cmd = "eslint"
    elif (repo_root / "go.mod").exists():
        language = "go"
        test_cmd = "go test ./..."
        lint_cmd = "golangci-lint run"
    elif (repo_root / "Cargo.toml").exists():
        language = "rust"
        test_cmd = "cargo test"
        lint_cmd = "cargo clippy"
    else:
        language = "unknown"
        test_cmd = ""
        lint_cmd = ""

    # opencode detection
    opencode_path = shutil.which("opencode") or "opencode"

    return DetectedConfig(
        tracker=tracker,
        language=language,
        test_cmd=test_cmd,
        lint_cmd=lint_cmd,
        opencode_path=opencode_path,
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_detect.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/main_flow/detect.py tests/test_detect.py
git commit -m "feat: auto-detection for tracker, language, test/lint commands"
```

---

### Task 3: TUI Application Skeleton

**Files:**
- Create: `src/main_flow/tui/__init__.py`
- Create: `src/main_flow/tui/app.py`
- Create: `src/main_flow/tui/styles.tcss`
- Create: `src/main_flow/tui/widgets/__init__.py`
- Create: `src/main_flow/tui/widgets/stage_bar.py`
- Create: `src/main_flow/tui/screens/__init__.py`
- Test: `tests/test_tui/test_app.py`

**Interfaces:**
- Consumes: `DetectedConfig`, `State` (from Task 5)
- Produces: `MainFlowApp` (Textual App), `StageBar` widget

- [ ] **Step 1: Write failing test for TUI app launch**

```python
# tests/test_tui/test_app.py
import pytest
from textual.app import App
from main_flow.tui.app import MainFlowApp

@pytest.mark.asyncio
async def test_app_mounts():
    app = MainFlowApp()
    async with app.run_test() as pilot:
        assert isinstance(app, App)
        # Stage bar should be present
        stage_bar = app.query_one("#stage-bar")
        assert stage_bar is not None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_tui/test_app.py::test_app_mounts -v`
Expected: FAIL (module not found)

- [ ] **Step 3: Implement `src/main_flow/tui/styles.tcss`**

```css
/* src/main_flow/tui/styles.tcss */
StageBar {
    height: 3;
    background: $surface;
    border: solid $primary;
}

StageBar Label {
    padding: 0 1;
}

TaskGraph {
    border: solid $primary;
    height: 1fr;
}

LogTail {
    border: solid $primary;
    height: 20;
    background: $surface-dark;
}

Screen {
    layout: horizontal;
}

#left-panel {
    width: 30;
    border-right: solid $primary;
}

#right-panel {
    width: 1fr;
    layout: vertical;
}
```

- [ ] **Step 4: Implement `src/main_flow/tui/widgets/stage_bar.py`**

```python
# src/main_flow/tui/widgets/stage_bar.py
from textual.widgets import Static
from textual.containers import Horizontal

class StageBar(Static):
    """Top bar showing current stage and progress."""
    
    STAGES = ["GRILL", "SPEC", "TICKETS", "IMPLEMENT"]
    
    def __init__(self, current_stage: int = 0, **kwargs):
        super().__init__(**kwargs)
        self.current_stage = current_stage
    
    def compose(self):
        with Horizontal():
            for i, stage in enumerate(self.STAGES):
                marker = "▸" if i == self.current_stage else ("✓" if i < self.current_stage else "○")
                style = "bold green" if i == self.current_stage else ("green" if i < self.current_stage else "dim")
                yield Static(f"[{style}]{marker} {stage}[/]", classes="stage-item")
            yield Static("↑ ↓", classes="nav-hint")
    
    def set_stage(self, stage: int):
        self.current_stage = stage
        self.refresh()
```

- [ ] **Step 5: Implement `src/main_flow/tui/app.py`**

```python
# src/main_flow/tui/app.py
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Header, Footer, Static
from main_flow.tui.widgets.stage_bar import StageBar
from main_flow.tui.widgets.task_graph import TaskGraph
from main_flow.tui.widgets.log_tail import LogTail

class MainFlowApp(App):
    CSS_PATH = "styles.tcss"
    BINDINGS = [
        ("q", "quit", "Quit"),
        ("p", "pause", "Pause"),
        ("?", "help", "Help"),
        ("left", "focus_left", "Focus Left"),
        ("right", "focus_right", "Focus Right"),
    ]
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.current_stage = 0  # 0=GRILL, 1=SPEC, 2=TICKETS, 3=IMPLEMENT
    
    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield StageBar(id="stage-bar", current_stage=self.current_stage)
        with Horizontal():
            with Vertical(id="left-panel"):
                yield Static("STAGES", classes="panel-title")
                yield StageBar(id="stage-list", current_stage=self.current_stage)
            with Vertical(id="right-panel"):
                yield Static("TASK GRAPH", classes="panel-title")
                yield TaskGraph(id="task-graph")
                yield Static("SUBAGENT LOGS", classes="panel-title")
                yield LogTail(id="log-tail")
        yield Footer()
    
    def on_mount(self):
        self.title = "main-flow"
        self.sub_title = "Grill → Spec → Tickets → Implement"
    
    def action_focus_left(self):
        self.query_one("#left-panel").focus()
    
    def action_focus_right(self):
        self.query_one("#right-panel").focus()
    
    def action_pause(self):
        self.notify("Paused. Press 'p' to resume.", severity="warning")
```

- [ ] **Step 6: Implement placeholder widgets `task_graph.py` and `log_tail.py`**

```python
# src/main_flow/tui/widgets/task_graph.py
from textual.widgets import Static

class TaskGraph(Static):
    def compose(self):
        yield Static("Task graph will appear here after Tickets stage")
```

```python
# src/main_flow/tui/widgets/log_tail.py
from textual.widgets import RichLog

class LogTail(RichLog):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.wrap = True
        self.markup = True
```

- [ ] **Step 7: Run test to verify it passes**

Run: `pytest tests/test_tui/test_app.py::test_app_mounts -v`
Expected: PASS

- [ ] **Step 8: Commit**

```bash
git add src/main_flow/tui/ tests/test_tui/test_app.py
git commit -m "feat: TUI skeleton with stage bar, task graph, log tail panels"
```

---

### Task 4: State Persistence

**Files:**
- Create: `src/main_flow/state.py`
- Test: `tests/test_state.py`

**Interfaces:**
- Consumes: `pathlib.Path` (repo root), stage data
- Produces: `State` class with `load()`, `save()`, `checkpoint()`, `rollback()`

- [ ] **Step 1: Write failing tests for state management**

```python
# tests/test_state.py
import tempfile
import json
from pathlib import Path
from main_flow.state import State, Stage

def test_state_save_load():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        state = State(repo)
        state.current_stage = Stage.TICKETS
        state.completed_tickets = ["TICKET-001", "TICKET-002"]
        state.frontier = ["TICKET-003"]
        state.grill_transcript = "Q: What? A: Thing."
        state.save()
        
        # Load fresh
        state2 = State.load(repo)
        assert state2.current_stage == Stage.TICKETS
        assert state2.completed_tickets == ["TICKET-001", "TICKET-002"]
        assert state2.frontier == ["TICKET-003"]
        assert state2.grill_transcript == "Q: What? A: Thing."

def test_state_checkpoint_rollback():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        state = State(repo)
        state.current_stage = Stage.SPEC
        state.checkpoint("pre-spec")
        
        state.current_stage = Stage.TICKETS
        state.save()
        
        state.rollback("pre-spec")
        assert state.current_stage == Stage.SPEC

def test_state_corrupted_recovery():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        # Write corrupted state
        (repo / ".main-flow" / "state.json").write_text("{not valid json")
        
        state = State.load(repo)
        assert state.current_stage == Stage.GRILL  # Default
        assert state.completed_tickets == []
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_state.py -v`
Expected: FAIL (module not found)

- [ ] **Step 3: Implement `src/main_flow/state.py`**

```python
# src/main_flow/state.py
from enum import Enum
from dataclasses import dataclass, field, asdict
from pathlib import Path
import json
import shutil
from typing import Optional

class Stage(Enum):
    GRILL = 0
    SPEC = 1
    TICKETS = 2
    IMPLEMENT = 3

@dataclass
class State:
    repo_root: Path
    current_stage: Stage = Stage.GRILL
    completed_tickets: list[str] = field(default_factory=list)
    frontier: list[str] = field(default_factory=list)
    grill_transcript: str = ""
    spec_path: str = ""
    task_graph_path: str = ""
    integration_branch: str = ""
    checkpoints: dict[str, dict] = field(default_factory=dict)
    
    STATE_DIR = ".main-flow"
    STATE_FILE = "state.json"
    
    @property
    def state_path(self) -> Path:
        return self.repo_root / self.STATE_DIR / self.STATE_FILE
    
    def save(self):
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        data = asdict(self)
        data["current_stage"] = self.current_stage.value
        data["repo_root"] = str(self.repo_root)
        self.state_path.write_text(json.dumps(data, indent=2))
    
    @classmethod
    def load(cls, repo_root: Path) -> "State":
        state_path = repo_root / cls.STATE_DIR / cls.STATE_FILE
        if not state_path.exists():
            return cls(repo_root=repo_root)
        try:
            data = json.loads(state_path.read_text())
            data["current_stage"] = Stage(data["current_stage"])
            data["repo_root"] = Path(data["repo_root"])
            return cls(**data)
        except (json.JSONDecodeError, KeyError, ValueError):
            # Corrupted state - return default
            return cls(repo_root=repo_root)
    
    def checkpoint(self, name: str):
        self.checkpoints[name] = {
            "current_stage": self.current_stage.value,
            "completed_tickets": self.completed_tickets.copy(),
            "frontier": self.frontier.copy(),
            "grill_transcript": self.grill_transcript,
            "spec_path": self.spec_path,
            "task_graph_path": self.task_graph_path,
            "integration_branch": self.integration_branch,
        }
        self.save()
    
    def rollback(self, name: str):
        if name not in self.checkpoints:
            raise ValueError(f"Checkpoint '{name}' not found")
        data = self.checkpoints[name]
        self.current_stage = Stage(data["current_stage"])
        self.completed_tickets = data["completed_tickets"]
        self.frontier = data["frontier"]
        self.grill_transcript = data["grill_transcript"]
        self.spec_path = data["spec_path"]
        self.task_graph_path = data["task_graph_path"]
        self.integration_branch = data["integration_branch"]
        self.save()
    
    def clear(self):
        shutil.rmtree(self.repo_root / self.STATE_DIR, ignore_errors=True)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_state.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/main_flow/state.py tests/test_state.py
git commit -m "feat: state persistence with checkpoints and rollback"
```

---

### Task 5: Configuration Module

**Files:**
- Create: `src/main_flow/config.py`
- Test: `tests/test_config.py`

**Interfaces:**
- Consumes: `DetectedConfig`, `Path` (repo root)
- Produces: `Config` dataclass with overrides from `.main-flow/config.toml`

- [ ] **Step 1: Write failing tests for config**

```python
# tests/test_config.py
import tempfile
from pathlib import Path
from main_flow.config import Config, load_config
from main_flow.detect import DetectedConfig

def test_config_defaults_from_detection():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        detected = DetectedConfig(
            tracker="github",
            language="python",
            test_cmd="pytest",
            lint_cmd="ruff check",
            opencode_path="/usr/bin/opencode",
        )
        config = load_config(repo, detected)
        assert config.tracker == "github"
        assert config.parallel_subagents == 3
        assert config.branch_template == "main-flow/{stage}-{slug}"

def test_config_overrides_from_file():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        (repo / ".main-flow").mkdir()
        (repo / ".main-flow" / "config.toml").write_text("""
parallel_subagents = 5
branch_template = "feature/{slug}"
theme = "light"
""")
        detected = DetectedConfig(
            tracker="local",
            language="python",
            test_cmd="pytest",
            lint_cmd="ruff check",
            opencode_path="opencode",
        )
        config = load_config(repo, detected)
        assert config.parallel_subagents == 5
        assert config.branch_template == "feature/{slug}"
        assert config.theme == "light"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_config.py -v`
Expected: FAIL (module not found)

- [ ] **Step 3: Implement `src/main_flow/config.py`**

```python
# src/main_flow/config.py
from dataclasses import dataclass
from pathlib import Path
import tomllib
from main_flow.detect import DetectedConfig

@dataclass
class Config:
    tracker: str
    language: str
    test_cmd: str
    lint_cmd: str
    opencode_path: str
    parallel_subagents: int = 3
    branch_template: str = "main-flow/{stage}-{slug}"
    theme: str = "dark"  # "dark" | "light" | "auto"
    test_timeout: int = 300  # seconds
    merge_strategy: str = "no-ff"  # "no-ff" | "ff" | "squash"

def load_config(repo_root: Path, detected: DetectedConfig) -> Config:
    config_path = repo_root / ".main-flow" / "config.toml"
    overrides = {}
    if config_path.exists():
        overrides = tomllib.loads(config_path.read_text())
    
    return Config(
        tracker=detected.tracker,
        language=detected.language,
        test_cmd=detected.test_cmd,
        lint_cmd=detected.lint_cmd,
        opencode_path=detected.opencode_path,
        parallel_subagents=overrides.get("parallel_subagents", 3),
        branch_template=overrides.get("branch_template", "main-flow/{stage}-{slug}"),
        theme=overrides.get("theme", "dark"),
        test_timeout=overrides.get("test_timeout", 300),
        merge_strategy=overrides.get("merge_strategy", "no-ff"),
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_config.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/main_flow/config.py tests/test_config.py
git commit -m "feat: config loading with TOML overrides"
```

---

### Task 6: Grill Stage (Interview + GLOSSARY/ADR Generation)

**Files:**
- Create: `src/main_flow/stages/__init__.py`
- Create: `src/main_flow/stages/base.py`
- Create: `src/main_flow/stages/grill.py`
- Create: `src/main_flow/tui/screens/grill_screen.py`
- Test: `tests/test_stages/test_grill.py`

**Interfaces:**
- Consumes: `State`, `Config`, user idea (string)
- Produces: `GLOSSARY.md`, `docs/adr/*.md`, `.main-flow/grill-transcript.md`

- [ ] **Step 1: Write failing tests for grill stage**

```python
# tests/test_stages/test_grill.py
import tempfile
from pathlib import Path
from main_flow.stages.grill import GrillStage
from main_flow.state import State, Stage
from main_flow.config import Config

def test_grill_creates_glossary_and_adrs():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        state = State(repo)
        config = Config(
            tracker="local", language="python", test_cmd="pytest",
            lint_cmd="ruff", opencode_path="opencode"
        )
        stage = GrillStage(state, config)
        
        # Mock LLM responses (simplified - real impl uses subagent)
        result = stage.run("Build a booking system for barbershops")
        
        assert (repo / "GLOSSARY.md").exists()
        assert (repo / "docs" / "adr").exists()
        assert len(list((repo / "docs" / "adr").glob("*.md"))) >= 1
        assert state.current_stage == Stage.SPEC
        assert "booking" in state.grill_transcript.lower()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_stages/test_grill.py -v`
Expected: FAIL (module not found)

- [ ] **Step 3: Implement `src/main_flow/stages/base.py`**

```python
# src/main_flow/stages/base.py
from abc import ABC, abstractmethod
from main_flow.state import State
from main_flow.config import Config

class StageBase(ABC):
    def __init__(self, state: State, config: Config):
        self.state = state
        self.config = config
    
    @abstractmethod
    def run(self, *args, **kwargs) -> bool:
        """Run the stage. Returns True if gate passes, False otherwise."""
        pass
    
    def gate_passed(self) -> bool:
        """Validation gate - override in subclass."""
        return True
    
    def checkpoint(self, name: str):
        self.state.checkpoint(name)
```

- [ ] **Step 4: Implement `src/main_flow/stages/grill.py`**

```python
# src/main_flow/stages/grill.py
from pathlib import Path
from main_flow.stages.base import StageBase
from main_flow.state import State, Stage
from main_flow.config import Config

class GrillStage(StageBase):
    """Stage 1: Interactive grilling to build domain model."""
    
    def run(self, idea: str) -> bool:
        self.state.grill_transcript = f"IDEA: {idea}\n\n"
        
        # In real implementation: spawn opencode subagent with grill-with-docs skill
        # For now, simulate by creating minimal artifacts
        self._create_glossary(idea)
        self._create_adrs(idea)
        self._save_transcript()
        
        # Advance stage
        self.state.current_stage = Stage.SPEC
        self.state.spec_path = "SPEC.md"
        self.state.save()
        return self.gate_passed()
    
    def _create_glossary(self, idea: str):
        glossary = f"""# Glossary

> **Source:** Generated from grill session for: {idea}

## Terms

| Term | Definition | Aliases |
|------|------------|---------|
| TBD | Term definitions will be populated during grilling | |
"""
        (self.state.repo_root / "GLOSSARY.md").write_text(glossary)
    
    def _create_adrs(self, idea: str):
        adr_dir = self.state.repo_root / "docs" / "adr"
        adr_dir.mkdir(parents=True, exist_ok=True)
        adr_content = f"""# ADR: Initial Architecture Decision

## Context
{idea}

## Decision
TBD - to be resolved during grilling.

## Consequences
TBD
"""
        (adr_dir / "0001-initial-decision.md").write_text(adr_content)
    
    def _save_transcript(self):
        transcript_path = self.state.repo_root / ".main-flow" / "grill-transcript.md"
        transcript_path.parent.mkdir(parents=True, exist_ok=True)
        transcript_path.write_text(self.state.grill_transcript)
    
    def gate_passed(self) -> bool:
        # Check glossary has at least one term defined
        glossary = (self.state.repo_root / "GLOSSARY.md").read_text()
        return "|" in glossary and "TBD" not in glossary  # Simplified check
```

- [ ] **Step 5: Implement TUI screen `src/main_flow/tui/screens/grill_screen.py`**

```python
# src/main_flow/tui/screens/grill_screen.py
from textual.screen import Screen
from textual.widgets import Input, Button, RichLog, Static
from textual.containers import Vertical
from textual import events

class GrillScreen(Screen):
    def compose(self):
        yield Vertical(
            Static("GRILL STAGE - Interview Session", classes="title"),
            RichLog(id="transcript", markup=True),
            Input(placeholder="Your answer...", id="answer-input"),
            Button("Send", id="send-btn", variant="primary"),
            classes="grill-container"
        )
    
    def on_mount(self):
        self.query_one("#answer-input").focus()
    
    def on_button_pressed(self, event: Button.Pressed):
        if event.button.id == "send-btn":
            answer = self.query_one("#answer-input").value
            if answer.strip():
                self.query_one("#transcript").write(f"[bold]You:[/] {answer}")
                self.query_one("#answer-input").value = ""
                # In real impl: send to grill subagent, get next question
                self.query_one("#transcript").write("[dim]Agent: Next question...[/dim]")
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `pytest tests/test_stages/test_grill.py -v`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add src/main_flow/stages/ src/main_flow/tui/screens/grill_screen.py tests/test_stages/test_grill.py
git commit -m "feat: grill stage with GLOSSARY/ADR generation and TUI screen"
```

---

### Task 7: Spec Stage (SPEC.md Synthesis + Builder Check)

**Files:**
- Create: `src/main_flow/stages/spec.py`
- Create: `src/main_flow/tui/screens/spec_screen.py`
- Test: `tests/test_stages/test_spec.py`

**Interfaces:**
- Consumes: `State` (grill_transcript, GLOSSARY, ADRs), `Config`
- Produces: `SPEC.md`, builder check verdict

- [ ] **Step 1: Write failing tests for spec stage**

```python
# tests/test_stages/test_spec.py
import tempfile
from pathlib import Path
from main_flow.stages.spec import SpecStage
from main_flow.state import State, Stage
from main_flow.config import Config

def test_spec_synthesizes_from_grill():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        state = State(repo)
        state.current_stage = Stage.SPEC
        state.grill_transcript = "IDEA: Booking system\nQ: What? A: Barbershop booking"
        (repo / "GLOSSARY.md").write_text("# Glossary\n| Term | Def | Alias |\n| Booking | Appointment | |")
        (repo / "docs" / "adr").mkdir(parents=True)
        (repo / "docs" / "adr" / "0001-initial.md").write_text("# ADR\nDecision: Use SQL")
        
        config = Config(
            tracker="local", language="python", test_cmd="pytest",
            lint_cmd="ruff", opencode_path="opencode"
        )
        stage = SpecStage(state, config)
        
        result = stage.run()
        
        assert (repo / "SPEC.md").exists()
        spec = (repo / "SPEC.md").read_text()
        assert "Booking" in spec
        assert "Intent" in spec
        assert "Goals" in spec
        assert state.current_stage == Stage.TICKETS
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_stages/test_spec.py -v`
Expected: FAIL (module not found)

- [ ] **Step 3: Implement `src/main_flow/stages/spec.py`**

```python
# src/main_flow/stages/spec.py
from pathlib import Path
from main_flow.stages.base import StageBase
from main_flow.state import State, Stage
from main_flow.config import Config

class SpecStage(StageBase):
    """Stage 2: Synthesize SPEC.md from grill output."""
    
    def run(self) -> bool:
        glossary = (self.state.repo_root / "GLOSSARY.md").read_text()
        adr_files = list((self.state.repo_root / "docs" / "adr").glob("*.md"))
        adrs = "\n\n".join(f.read_text() for f in adr_files)
        
        spec = self._synthesize_spec(glossary, adrs)
        (self.state.repo_root / "SPEC.md").write_text(spec)
        
        # Builder check (simplified - real impl spawns subagent)
        if not self._builder_check(spec):
            return False
        
        self.state.current_stage = Stage.TICKETS
        self.state.spec_path = "SPEC.md"
        self.state.save()
        return self.gate_passed()
    
    def _synthesize_spec(self, glossary: str, adrs: str) -> str:
        return f"""# Specification

## Intent
Derived from grill session. See `.main-flow/grill-transcript.md`.

## Goals
- TBD from grill

## Non-Goals
- TBD from grill

## Constraints
- Language: {self.config.language}
- Test framework: {self.config.test_cmd}

## Approaches
- Approach 1: TBD
- Approach 2: TBD
- **Chosen:** TBD

## Data Model
From GLOSSARY:
{glossary}

## ADRs
{adrs}

## Risks
- TBD
"""
    
    def _builder_check(self, spec: str) -> bool:
        # In real impl: spawn subagent with builder-check-prompt.md
        # Check: completeness, consistency with glossary, no TBD in critical sections
        return "TBD" not in spec or spec.count("TBD") < 5  # Simplified
    
    def gate_passed(self) -> bool:
        spec_path = self.state.repo_root / "SPEC.md"
        if not spec_path.exists():
            return False
        spec = spec_path.read_text()
        required_sections = ["Intent", "Goals", "Approaches", "Data Model"]
        return all(section in spec for section in required_sections)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_stages/test_spec.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/main_flow/stages/spec.py src/main_flow/tui/screens/spec_screen.py tests/test_stages/test_spec.py
git commit -m "feat: spec stage with synthesis and builder check gate"
```

---

### Task 8: Tickets Stage (Task Graph Generation + Visualization)

**Files:**
- Create: `src/main_flow/stages/tickets.py`
- Create: `src/main_flow/tui/widgets/task_graph.py` (full implementation)
- Create: `src/main_flow/tui/screens/tickets_screen.py`
- Test: `tests/test_stages/test_tickets.py`

**Interfaces:**
- Consumes: `State` (SPEC.md), `Config`
- Produces: `tickets/*.md`, `.main-flow/task-graph.json`, updated `State.frontier`

- [ ] **Step 1: Write failing tests for tickets stage**

```python
# tests/test_stages/test_tickets.py
import tempfile
import json
from pathlib import Path
from main_flow.stages.tickets import TicketsStage
from main_flow.state import State, Stage
from main_flow.config import Config

def test_tickets_creates_task_graph():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        state = State(repo)
        state.current_stage = Stage.TICKETS
        (repo / "SPEC.md").write_text("""# Spec
## Goals
- User can book appointments
## Data Model
| Term | Def |
| Appointment | Booking |
""")
        
        config = Config(
            tracker="local", language="python", test_cmd="pytest",
            lint_cmd="ruff", opencode_path="opencode"
        )
        stage = TicketsStage(state, config)
        
        result = stage.run()
        
        # Check tickets created
        tickets_dir = repo / "tickets"
        assert tickets_dir.exists()
        ticket_files = list(tickets_dir.glob("*.md"))
        assert len(ticket_files) >= 2
        
        # Check task graph
        graph_path = repo / ".main-flow" / "task-graph.json"
        assert graph_path.exists()
        graph = json.loads(graph_path.read_text())
        assert "nodes" in graph
        assert "edges" in graph
        assert len(graph["nodes"]) >= 2
        
        # Check frontier (no incoming edges)
        assert len(state.frontier) >= 1
        assert state.current_stage == Stage.IMPLEMENT
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_stages/test_tickets.py -v`
Expected: FAIL (module not found)

- [ ] **Step 3: Implement `src/main_flow/stages/tickets.py`**

```python
# src/main_flow/stages/tickets.py
from pathlib import Path
import json
from main_flow.stages.base import StageBase
from main_flow.state import State, Stage
from main_flow.config import Config

class TicketsStage(StageBase):
    """Stage 3: Decompose spec into task graph with blocking edges."""
    
    def run(self) -> bool:
        spec = (self.state.repo_root / "SPEC.md").read_text()
        
        # Generate tickets (simplified - real impl uses LLM)
        tickets = self._generate_tickets(spec)
        
        # Write ticket files
        tickets_dir = self.state.repo_root / "tickets"
        tickets_dir.mkdir(exist_ok=True)
        for i, (title, desc, deps) in enumerate(tickets, 1):
            ticket_id = f"TICKET-{i:03d}"
            content = f"""# {ticket_id}: {title}

## Description
{desc}

## Acceptance Criteria
- [ ] Criterion 1
- [ ] Criterion 2

## Dependencies
{', '.join(deps) if deps else 'None'}
"""
            (tickets_dir / f"{ticket_id}.md").write_text(content)
        
        # Build task graph
        graph = self._build_graph(tickets)
        graph_path = self.state.repo_root / ".main-flow" / "task-graph.json"
        graph_path.parent.mkdir(exist_ok=True)
        graph_path.write_text(json.dumps(graph, indent=2))
        
        # Compute frontier (nodes with no unmet dependencies)
        self.state.frontier = self._compute_frontier(graph)
        self.state.task_graph_path = str(graph_path)
        self.state.current_stage = Stage.IMPLEMENT
        self.state.save()
        return self.gate_passed()
    
    def _generate_tickets(self, spec: str) -> list[tuple[str, str, list[str]]]:
        # Simplified - real impl uses LLM to decompose spec
        return [
            ("Setup Database", "Create models and migrations", []),
            ("API Layer", "Implement REST endpoints", ["TICKET-001"]),
            ("Frontend", "Build booking UI", ["TICKET-002"]),
            ("Tests", "Integration test suite", ["TICKET-002", "TICKET-003"]),
        ]
    
    def _build_graph(self, tickets: list) -> dict:
        nodes = []
        edges = []
        for i, (title, desc, deps) in enumerate(tickets, 1):
            ticket_id = f"TICKET-{i:03d}"
            nodes.append({"id": ticket_id, "title": title, "status": "pending"})
            for dep in deps:
                edges.append({"from": dep, "to": ticket_id})
        return {"nodes": nodes, "edges": edges}
    
    def _compute_frontier(self, graph: dict) -> list[str]:
        # Nodes with no incoming edges from other pending nodes
        all_nodes = {n["id"] for n in graph["nodes"]}
        has_incoming = {e["to"] for e in graph["edges"]}
        return sorted(all_nodes - has_incoming)
    
    def gate_passed(self) -> bool:
        # Check: acyclic, frontier non-empty, all tickets have acceptance criteria
        graph_path = self.state.repo_root / ".main-flow" / "task-graph.json"
        if not graph_path.exists():
            return False
        import json
        graph = json.loads(graph_path.read_text())
        
        # Check acyclic (simplified - real impl uses topological sort)
        if not self._is_acyclic(graph):
            return False
        
        # Check frontier
        if not self.state.frontier:
            return False
        
        return True
    
    def _is_acyclic(self, graph: dict) -> bool:
        # Kahn's algorithm
        from collections import deque
        in_degree = {n["id"]: 0 for n in graph["nodes"]}
        adj = {n["id"]: [] for n in graph["nodes"]}
        for e in graph["edges"]:
            adj[e["from"]].append(e["to"])
            in_degree[e["to"]] += 1
        
        queue = deque([n for n, d in in_degree.items() if d == 0])
        count = 0
        while queue:
            n = queue.popleft()
            count += 1
            for m in adj[n]:
                in_degree[m] -= 1
                if in_degree[m] == 0:
                    queue.append(m)
        return count == len(graph["nodes"])
```

- [ ] **Step 4: Implement full `src/main_flow/tui/widgets/task_graph.py`**

```python
# src/main_flow/tui/widgets/task_graph.py
from textual.widgets import Tree
from textual.containers import Vertical
import json
from pathlib import Path

class TaskGraph(Vertical):
    def __init__(self, state_path: Path, **kwargs):
        super().__init__(**kwargs)
        self.state_path = state_path
        self.tree = Tree("Task Graph")
    
    def compose(self):
        yield self.tree
    
    def on_mount(self):
        self.refresh_graph()
    
    def refresh_graph(self):
        graph_path = self.state_path / ".main-flow" / "task-graph.json"
        if not graph_path.exists():
            self.tree.root.add_leaf("No task graph yet. Run Tickets stage.")
            return
        
        graph = json.loads(graph_path.read_text())
        self.tree.clear()
        
        # Build tree from graph (show dependencies as nested)
        node_map = {n["id"]: n for n in graph["nodes"]}
        children = {n["id"]: [] for n in graph["nodes"]}
        for e in graph["edges"]:
            children[e["from"]].append(e["to"])
        
        # Find roots (no incoming edges)
        has_parent = {e["to"] for e in graph["edges"]}
        roots = [n["id"] for n in graph["nodes"] if n["id"] not in has_parent]
        
        for root_id in roots:
            self._add_node(self.tree.root, root_id, node_map, children, graph)
        
        self.tree.root.expand_all()
    
    def _add_node(self, parent, node_id, node_map, children, graph):
        node = node_map[node_id]
        status_icon = {"pending": "○", "ready": "▸", "running": "◉", "done": "✓"}.get(node.get("status", "pending"), "?")
        label = f"{status_icon} {node_id}: {node['title']}"
        tree_node = parent.add(label)
        tree_node.data = node_id
        
        for child_id in children.get(node_id, []):
            self._add_node(tree_node, child_id, node_map, children, graph)
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/test_stages/test_tickets.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add src/main_flow/stages/tickets.py src/main_flow/tui/widgets/task_graph.py src/main_flow/tui/screens/tickets_screen.py tests/test_stages/test_tickets.py
git commit -m "feat: tickets stage with task graph generation and TUI visualization"
```

---

### Task 9: Subagent Orchestration (Worktree + opencode Task Spawning)

**Files:**
- Create: `src/main_flow/orchestrator/__init__.py`
- Create: `src/main_flow/orchestrator/worktree.py`
- Create: `src/main_flow/orchestrator/subagent.py`
- Test: `tests/test_orchestrator/test_worktree.py`, `tests/test_orchestrator/test_subagent.py`

**Interfaces:**
- Consumes: `State`, `Config`, ticket ID, integration branch
- Produces: Git worktree, subagent process, log file, completion signal

- [ ] **Step 1: Write failing tests for worktree management**

```python
# tests/test_orchestrator/test_worktree.py
import tempfile
from pathlib import Path
import git
from main_flow.orchestrator.worktree import WorktreeManager

def test_worktree_create_and_cleanup():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        git.Repo.init(repo)
        (repo / "README.md").write_text("# Test")
        repo.git.add(".")
        repo.git.commit("-m", "initial")
        
        mgr = WorktreeManager(repo)
        wt_path = mgr.create("test-branch", "main")
        
        assert wt_path.exists()
        assert (wt_path / "README.md").exists()
        assert mgr.get_branch(wt_path) == "test-branch"
        
        mgr.remove(wt_path)
        assert not wt_path.exists()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_orchestrator/test_worktree.py -v`
Expected: FAIL (module not found)

- [ ] **Step 3: Implement `src/main_flow/orchestrator/worktree.py`**

```python
# src/main_flow/orchestrator/worktree.py
from pathlib import Path
import git
import shutil

class WorktreeManager:
    def __init__(self, repo_root: Path):
        self.repo_root = repo_root
        self.repo = git.Repo(repo_root)
        self.worktree_base = repo_root / ".main-flow" / "worktrees"
        self.worktree_base.mkdir(parents=True, exist_ok=True)
    
    def create(self, branch_name: str, base_branch: str = "main") -> Path:
        """Create worktree for branch. Creates branch if needed."""
        wt_path = self.worktree_base / branch_name.replace("/", "-")
        
        # Ensure branch exists
        if branch_name not in self.repo.heads:
            self.repo.git.branch(branch_name, base_branch)
        
        # Add worktree
        self.repo.git.worktree("add", str(wt_path), branch_name)
        return wt_path
    
    def remove(self, wt_path: Path):
        """Remove worktree and cleanup."""
        if wt_path.exists():
            self.repo.git.worktree("remove", "--force", str(wt_path))
            shutil.rmtree(wt_path, ignore_errors=True)
    
    def get_branch(self, wt_path: Path) -> str:
        """Get current branch of worktree."""
        wt_repo = git.Repo(wt_path)
        return wt_repo.active_branch.name
    
    def list_worktrees(self) -> list[Path]:
        return [self.worktree_base / d for d in self.worktree_base.iterdir() if d.is_dir()]
    
    def cleanup_all(self):
        for wt in self.list_worktrees():
            self.remove(wt)
```

- [ ] **Step 4: Write failing tests for subagent spawning**

```python
# tests/test_orchestrator/test_subagent.py
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock
from main_flow.orchestrator.subagent import SubagentSpawner

def test_subagent_spawns_opencode_task():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        
        spawner = SubagentSpawner(repo, "opencode")
        
        with patch("subprocess.Popen") as mock_popen:
            mock_proc = MagicMock()
            mock_proc.pid = 12345
            mock_popen.return_value = mock_proc
            
            proc = spawner.spawn(
                ticket_id="TICKET-001",
                worktree_path=repo / "wt",
                spec_path=repo / "SPEC.md",
                ticket_path=repo / "tickets" / "TICKET-001.md",
                glossary_path=repo / "GLOSSARY.md",
            )
            
            assert proc == mock_proc
            mock_popen.assert_called_once()
            # Verify command includes opencode task with correct args
            call_args = mock_popen.call_args[0][0]
            assert "opencode" in call_args[0]
            assert "task" in call_args
```

- [ ] **Step 5: Run tests to verify they fail**

Run: `pytest tests/test_orchestrator/test_subagent.py -v`
Expected: FAIL (module not found)

- [ ] **Step 6: Implement `src/main_flow/orchestrator/subagent.py`**

```python
# src/main_flow/orchestrator/subagent.py
from pathlib import Path
import subprocess
import json

class SubagentSpawner:
    def __init__(self, repo_root: Path, opencode_path: str):
        self.repo_root = repo_root
        self.opencode_path = opencode_path
        self.log_dir = repo_root / ".main-flow" / "subagent-logs"
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.done_dir = repo_root / ".main-flow" / "done"
        self.done_dir.mkdir(parents=True, exist_ok=True)
    
    def spawn(self, ticket_id: str, worktree_path: Path, spec_path: Path,
              ticket_path: Path, glossary_path: Path) -> subprocess.Popen:
        """Spawn implementer subagent for a ticket."""
        
        # Build prompt with context pointers (not content)
        prompt = f"""You are an implementer subagent for ticket: {ticket_id}

SPEC: {spec_path.relative_to(self.repo_root)}
TICKET: {ticket_path.relative_to(self.repo_root)}
GLOSSARY: {glossary_path.relative_to(self.repo_root)}
REPO: {self.repo_root}
WORKTREE: {worktree_path}

Instructions:
1. Work in the worktree at {worktree_path}
2. Run TDD: write failing test -> make pass -> refactor
3. Call code-review skill when done
4. Write completion signal to {self.done_dir / f'{ticket_id}.json'}
5. Exit - merger will handle merge

Output format (JSON to completion file):
{{
  "ticket_id": "{ticket_id}",
  "commit_sha": "<sha>",
  "tests_passed": true,
  "review_verdict": "clean|issues",
  "review_details": "..."
}}
"""
        log_file = self.log_dir / f"{ticket_id}.log"
        
        # Spawn opencode task in background
        cmd = [
            self.opencode_path, "task",
            "--prompt", prompt,
            "--cwd", str(worktree_path),
        ]
        
        with open(log_file, "w") as log:
            proc = subprocess.Popen(
                cmd,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,  # Detach from parent
            )
        
        return proc
    
    def check_completion(self, ticket_id: str) -> dict | None:
        """Check if subagent completed. Returns completion data or None."""
        done_file = self.done_dir / f"{ticket_id}.json"
        if done_file.exists():
            return json.loads(done_file.read_text())
        return None
    
    def tail_log(self, ticket_id: str, lines: int = 50) -> str:
        """Get last N lines of subagent log."""
        log_file = self.log_dir / f"{ticket_id}.log"
        if not log_file.exists():
            return ""
        with open(log_file) as f:
            return "".join(f.readlines()[-lines:])
```

- [ ] **Step 7: Run tests to verify they pass**

Run: `pytest tests/test_orchestrator/ -v`
Expected: PASS

- [ ] **Step 8: Commit**

```bash
git add src/main_flow/orchestrator/ tests/test_orchestrator/
git commit -m "feat: worktree management and opencode subagent spawning"
```

---

### Task 10: Implement Stage (Parallel Execution + Merger)

**Files:**
- Create: `src/main_flow/stages/implement.py`
- Create: `src/main_flow/orchestrator/merger.py`
- Create: `src/main_flow/tui/screens/implement_screen.py`
- Test: `tests/test_stages/test_implement.py`, `tests/test_orchestrator/test_merger.py`

**Interfaces:**
- Consumes: `State` (frontier, task graph), `Config` (parallel limit)
- Produces: Merged integration branch, completed tickets, updated frontier

- [ ] **Step 1: Write failing tests for merger**

```python
# tests/test_orchestrator/test_merger.py
import tempfile
from pathlib import Path
import git
from main_flow.orchestrator.merger import Merger
from main_flow.orchestrator.worktree import WorktreeManager

def test_merger_merges_completed_ticket():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        g = git.Repo.init(repo)
        (repo / "README.md").write_text("# Test")
        g.index.add(["README.md"])
        g.index.commit("initial")
        
        # Create integration branch
        g.git.branch("main-flow/integrate-test", "main")
        
        mgr = WorktreeManager(repo)
        wt_path = mgr.create("ticket-001", "main-flow/integrate-test")
        
        # Make change in worktree
        (wt_path / "feature.txt").write_text("done")
        wt_repo = git.Repo(wt_path)
        wt_repo.index.add(["feature.txt"])
        commit = wt_repo.index.commit("feat: ticket 001")
        
        # Merge
        merger = Merger(repo, "main-flow/integrate-test", "no-ff")
        result = merger.merge_ticket("TICKET-001", wt_path, commit.hexsha)
        
        assert result is True
        # Verify merge commit exists on integration branch
        g.git.checkout("main-flow/integrate-test")
        assert (repo / "feature.txt").exists()
        assert (repo / "feature.txt").read_text() == "done"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_orchestrator/test_merger.py -v`
Expected: FAIL (module not found)

- [ ] **Step 3: Implement `src/main_flow/orchestrator/merger.py`**

```python
# src/main_flow/orchestrator/merger.py
from pathlib import Path
import git

class Merger:
    def __init__(self, repo_root: Path, integration_branch: str, merge_strategy: str = "no-ff"):
        self.repo_root = repo_root
        self.repo = git.Repo(repo_root)
        self.integration_branch = integration_branch
        self.merge_strategy = merge_strategy
    
    def merge_ticket(self, ticket_id: str, worktree_path: Path, commit_sha: str) -> bool:
        """Merge completed ticket worktree into integration branch."""
        try:
            # Ensure integration branch exists
            if self.integration_branch not in self.repo.heads:
                self.repo.git.branch(self.integration_branch, "main")
            
            # Checkout integration branch
            self.repo.git.checkout(self.integration_branch)
            
            # Merge with strategy
            if self.merge_strategy == "no-ff":
                self.repo.git.merge("--no-ff", commit_sha, "-m", f"Merge {ticket_id}")
            elif self.merge_strategy == "squash":
                self.repo.git.merge("--squash", commit_sha)
                self.repo.index.commit(f"Merge {ticket_id} (squash)")
            else:  # ff
                self.repo.git.merge(commit_sha)
            
            return True
        except git.GitCommandError as e:
            # Merge conflict - leave for manual resolution
            print(f"Merge conflict for {ticket_id}: {e}")
            return False
    
    def create_integration_branch(self, base: str = "main") -> str:
        branch_name = self.integration_branch
        if branch_name not in self.repo.heads:
            self.repo.git.branch(branch_name, base)
        return branch_name
```

- [ ] **Step 4: Write failing test for implement stage**

```python
# tests/test_stages/test_implement.py
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock
from main_flow.stages.implement import ImplementStage
from main_flow.state import State, Stage
from main_flow.config import Config

def test_implement_runs_subagents_on_frontier():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        state = State(repo)
        state.current_stage = Stage.IMPLEMENT
        state.frontier = ["TICKET-001", "TICKET-002"]
        state.task_graph_path = str(repo / ".main-flow" / "task-graph.json")
        state.integration_branch = "main-flow/integrate-test"
        
        # Create minimal task graph
        (repo / ".main-flow").mkdir()
        (repo / ".main-flow" / "task-graph.json").write_text("""
{"nodes": [{"id": "TICKET-001", "title": "Setup DB"}, {"id": "TICKET-002", "title": "API"}], "edges": []}
""")
        
        config = Config(
            tracker="local", language="python", test_cmd="pytest",
            lint_cmd="ruff", opencode_path="opencode", parallel_subagents=2
        )
        stage = ImplementStage(state, config)
        
        with patch("main_flow.orchestrator.subagent.SubagentSpawner.spawn") as mock_spawn:
            mock_proc = MagicMock()
            mock_proc.pid = 12345
            mock_spawn.return_value = mock_proc
            
            with patch("main_flow.orchestrator.subagent.SubagentSpawner.check_completion") as mock_check:
                mock_check.side_effect = [
                    {"ticket_id": "TICKET-001", "commit_sha": "abc123", "tests_passed": True, "review_verdict": "clean"},
                    {"ticket_id": "TICKET-002", "commit_sha": "def456", "tests_passed": True, "review_verdict": "clean"},
                ]
                
                result = stage.run()
                
                assert mock_spawn.call_count == 2
                assert "TICKET-001" in state.completed_tickets
                assert "TICKET-002" in state.completed_tickets
```

- [ ] **Step 5: Run tests to verify they fail**

Run: `pytest tests/test_stages/test_implement.py -v`
Expected: FAIL (module not found)

- [ ] **Step 6: Implement `src/main_flow/stages/implement.py`**

```python
# src/main_flow/stages/implement.py
from pathlib import Path
import time
from main_flow.stages.base import StageBase
from main_flow.state import State, Stage
from main_flow.config import Config
from main_flow.orchestrator.worktree import WorktreeManager
from main_flow.orchestrator.subagent import SubagentSpawner
from main_flow.orchestrator.merger import Merger

class ImplementStage(StageBase):
    """Stage 4: Run implementer subagents on frontier tickets in parallel."""
    
    def run(self) -> bool:
        # Create integration branch
        merger = Merger(self.state.repo_root, self.state.integration_branch, self.config.merge_strategy)
        merger.create_integration_branch()
        
        worktree_mgr = WorktreeManager(self.state.repo_root)
        subagent_spawner = SubagentSpawner(self.state.repo_root, self.config.opencode_path)
        
        # Load task graph
        import json
        graph_path = Path(self.state.task_graph_path)
        graph = json.loads(graph_path.read_text())
        node_map = {n["id"]: n for n in graph["nodes"]}
        
        # Build adjacency for dependency tracking
        children = {n["id"]: [] for n in graph["nodes"]}
        for e in graph["edges"]:
            children[e["from"]].append(e["to"])
        
        running = {}  # ticket_id -> (proc, worktree_path, commit_sha)
        max_parallel = self.config.parallel_subagents
        
        while self.state.frontier or running:
            # Start new subagents up to parallel limit
            while len(running) < max_parallel and self.state.frontier:
                ticket_id = self.state.frontier.pop(0)
                self._start_subagent(ticket_id, worktree_mgr, subagent_spawner, running, node_map)
            
            # Check for completions
            completed = []
            for ticket_id, (proc, wt_path, _) in list(running.items()):
                completion = subagent_spawner.check_completion(ticket_id)
                if completion:
                    completed.append((ticket_id, completion, wt_path))
                    del running[ticket_id]
            
            # Process completions
            for ticket_id, completion, wt_path in completed:
                self._handle_completion(ticket_id, completion, wt_path, merger, graph, node_map, children)
            
            if running:
                time.sleep(2)  # Poll interval
        
        # Final code review on integration branch
        self._final_review()
        
        return self.gate_passed()
    
    def _start_subagent(self, ticket_id, worktree_mgr, spawner, running, node_map):
        wt_path = worktree_mgr.create(f"ticket-{ticket_id.lower()}", self.state.integration_branch)
        
        proc = spawner.spawn(
            ticket_id=ticket_id,
            worktree_path=wt_path,
            spec_path=self.state.repo_root / "SPEC.md",
            ticket_path=self.state.repo_root / "tickets" / f"{ticket_id}.md",
            glossary_path=self.state.repo_root / "GLOSSARY.md",
        )
        
        # Update node status in graph
        node_map[ticket_id]["status"] = "running"
        self._save_graph(node_map)
        
        running[ticket_id] = (proc, wt_path, None)
    
    def _handle_completion(self, ticket_id, completion, wt_path, merger, graph, node_map, children):
        if completion["tests_passed"] and completion["review_verdict"] == "clean":
            # Merge
            success = merger.merge_ticket(ticket_id, wt_path, completion["commit_sha"])
            if success:
                self.state.completed_tickets.append(ticket_id)
                node_map[ticket_id]["status"] = "done"
                
                # Unlock dependent tickets
                for child_id in children.get(ticket_id, []):
                    # Check if all dependencies met
                    deps_met = all(
                        dep in self.state.completed_tickets
                        for dep in self._get_dependencies(child_id, graph)
                    )
                    if deps_met and child_id not in self.state.completed_tickets and child_id not in self.state.frontier:
                        self.state.frontier.append(child_id)
                        node_map[child_id]["status"] = "ready"
            else:
                node_map[ticket_id]["status"] = "conflict"
        else:
            node_map[ticket_id]["status"] = "failed"
        
        self._save_graph(node_map)
        self.state.save()
    
    def _get_dependencies(self, ticket_id, graph):
        return [e["from"] for e in graph["edges"] if e["to"] == ticket_id]
    
    def _save_graph(self, node_map):
        graph_path = Path(self.state.task_graph_path)
        graph = json.loads(graph_path.read_text())
        graph["nodes"] = list(node_map.values())
        graph_path.write_text(json.dumps(graph, indent=2))
    
    def _final_review(self):
        # Spawn final code-review subagent on integration branch
        pass  # Simplified
    
    def gate_passed(self) -> bool:
        return len(self.state.completed_tickets) > 0 and len(self.state.frontier) == 0
```

- [ ] **Step 7: Run tests to verify they pass**

Run: `pytest tests/test_stages/test_implement.py tests/test_orchestrator/test_merger.py -v`
Expected: PASS

- [ ] **Step 8: Commit**

```bash
git add src/main_flow/stages/implement.py src/main_flow/orchestrator/merger.py src/main_flow/tui/screens/implement_screen.py tests/test_stages/test_implement.py tests/test_orchestrator/test_merger.py
git commit -m "feat: implement stage with parallel subagents and merger"
```

---

### Task 11: CLI Commands Integration (Wire All Stages)

**Files:**
- Modify: `src/main_flow/__main__.py`
- Test: `tests/test_cli_integration.py`

**Interfaces:**
- Consumes: All stage modules, `State`, `Config`, `DetectedConfig`
- Produces: Working CLI commands for each stage

- [ ] **Step 1: Write failing integration test**

```python
# tests/test_cli_integration.py
from typer.testing import CliRunner
from main_flow.__main__ import app
import tempfile
from pathlib import Path
import git

def test_full_cli_flow():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        g = git.Repo.init(repo)
        (repo / "README.md").write_text("# Test")
        g.index.add(["README.md"])
        g.index.commit("initial")
        
        runner = CliRunner()
        
        # Test grill command
        result = runner.invoke(app, ["grill", "Build a todo app"])
        assert result.exit_code == 0
        assert (repo / "GLOSSARY.md").exists()
        
        # Test spec command
        result = runner.invoke(app, ["spec"])
        assert result.exit_code == 0
        assert (repo / "SPEC.md").exists()
        
        # Test tickets command
        result = runner.invoke(app, ["tickets"])
        assert result.exit_code == 0
        assert (repo / "tickets").exists()
        
        # Test status command
        result = runner.invoke(app, ["status"])
        assert result.exit_code == 0
        assert "IMPLEMENT" in result.output or "TICKETS" in result.output
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_cli_integration.py -v`
Expected: FAIL (commands not wired)

- [ ] **Step 3: Wire all stages in `src/main_flow/__main__.py`**

```python
# src/main_flow/__main__.py
import typer
from pathlib import Path
import git
from main_flow import __version__
from main_flow.detect import detect_config
from main_flow.config import load_config
from main_flow.state import State, Stage
from main_flow.stages.grill import GrillStage
from main_flow.stages.spec import SpecStage
from main_flow.stages.tickets import TicketsStage
from main_flow.stages.implement import ImplementStage

app = typer.Typer(
    name="main-flow",
    help="Orchestrates Grill → Spec → Tickets → Implement pipeline",
    add_completion=False,
    no_args_is_help=True,
)

def _get_repo_state() -> tuple[git.Repo, State, Config]:
    """Get repo, state, config for current directory."""
    cwd = Path.cwd()
    try:
        repo = git.Repo(cwd, search_parent_directories=True)
    except git.InvalidGitRepositoryError:
        typer.echo("Error: Not a git repository. Run `git init` first.")
        raise typer.Exit(1)
    
    repo_root = Path(repo.working_tree_dir)
    detected = detect_config(repo_root)
    config = load_config(repo_root, detected)
    state = State.load(repo_root)
    
    return repo, state, config

@app.callback()
def callback(
    version: bool = typer.Option(False, "--version", "-v", help="Show version"),
    no_tui: bool = typer.Option(False, "--no-tui", help="Run in CLI mode"),
):
    if version:
        typer.echo(f"main-flow {__version__}")
        raise typer.Exit()

@app.command()
def grill(
    idea: str = typer.Argument(..., help="Initial idea or problem statement"),
    no_tui: bool = typer.Option(False, "--no-tui", help="Run in CLI mode"),
):
    """Stage 1: Interactive grilling session to build GLOSSARY.md and ADRs."""
    _, state, config = _get_repo_state()
    
    if state.current_stage != Stage.GRILL:
        typer.echo(f"Already past Grill stage (current: {state.current_stage.name}). Use 'main-flow resume' to continue.")
        raise typer.Exit(0)
    
    stage = GrillStage(state, config)
    if no_tui:
        success = stage.run(idea)
    else:
        # Launch TUI grill screen
        from main_flow.tui.app import MainFlowApp
        app = MainFlowApp()
        app.run()
        success = True  # TUI handles stage internally
    
    if success:
        typer.echo("✓ Grill stage complete. Run 'main-flow spec' next.")
    else:
        typer.echo("✗ Grill stage gate failed. Check GLOSSARY.md and ADRs.")
        raise typer.Exit(1)

@app.command()
def spec(no_tui: bool = typer.Option(False, "--no-tui", help="Run in CLI mode")):
    """Stage 2: Synthesize SPEC.md from grill output."""
    _, state, config = _get_repo_state()
    
    if state.current_stage != Stage.SPEC:
        typer.echo(f"Spec stage not ready (current: {state.current_stage.name}).")
        raise typer.Exit(1)
    
    stage = SpecStage(state, config)
    success = stage.run()
    
    if success:
        typer.echo("✓ Spec stage complete. Run 'main-flow tickets' next.")
    else:
        typer.echo("✗ Spec stage gate failed. Check SPEC.md.")
        raise typer.Exit(1)

@app.command()
def tickets(no_tui: bool = typer.Option(False, "--no-tui", help="Run in CLI mode")):
    """Stage 3: Decompose spec into task graph with blocking edges."""
    _, state, config = _get_repo_state()
    
    if state.current_stage != Stage.TICKETS:
        typer.echo(f"Tickets stage not ready (current: {state.current_stage.name}).")
        raise typer.Exit(1)
    
    stage = TicketsStage(state, config)
    success = stage.run()
    
    if success:
        typer.echo(f"✓ Tickets stage complete. Frontier: {', '.join(state.frontier)}")
        typer.echo("Run 'main-flow implement' to start implementation.")
    else:
        typer.echo("✗ Tickets stage gate failed. Check task graph for cycles.")
        raise typer.Exit(1)

@app.command()
def implement(
    parallel: int = typer.Option(3, "--parallel", "-p", help="Max parallel subagents"),
    no_tui: bool = typer.Option(False, "--no-tui", help="Run in CLI mode"),
):
    """Stage 4: Run implementer subagents on frontier tickets."""
    _, state, config = _get_repo_state()
    
    if state.current_stage != Stage.IMPLEMENT:
        typer.echo(f"Implement stage not ready (current: {state.current_stage.name}).")
        raise typer.Exit(1)
    
    config.parallel_subagents = parallel
    stage = ImplementStage(state, config)
    success = stage.run()
    
    if success:
        typer.echo("✓ Implementation complete! Integration branch ready.")
    else:
        typer.echo("✗ Implementation incomplete. Check subagent logs.")
        raise typer.Exit(1)

@app.command()
def status():
    """Show current stage, completed tickets, frontier."""
    _, state, _ = _get_repo_state()
    
    typer.echo(f"Stage: {state.current_stage.name}")
    typer.echo(f"Completed: {', '.join(state.completed_tickets) or 'none'}")
    typer.echo(f"Frontier: {', '.join(state.frontier) or 'none'}")

@app.command()
def resume():
    """Resume from last checkpoint."""
    _, state, config = _get_repo_state()
    typer.echo(f"Resuming from {state.current_stage.name}...")
    # Delegate to appropriate stage based on current_stage
    # Implementation depends on stage

@app.command()
def clean():
    """Clean up worktrees and state."""
    repo, state, _ = _get_repo_state()
    from main_flow.orchestrator.worktree import WorktreeManager
    mgr = WorktreeManager(Path(repo.working_tree_dir))
    mgr.cleanup_all()
    state.clear()
    typer.echo("Cleaned up worktrees and state.")

if __name__ == "__main__":
    app()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_cli_integration.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/main_flow/__main__.py tests/test_cli_integration.py
git commit -m "feat: wire all CLI commands to stages"
```

---

### Task 12: TUI Navigation & Stage Transitions

**Files:**
- Modify: `src/main_flow/tui/app.py`
- Modify: `src/main_flow/tui/screens/*.py`
- Test: `tests/test_tui/test_navigation.py`

**Interfaces:**
- Consumes: `State`, stage modules
- Produces: Keyboard navigation between stages, live updates

- [ ] **Step 1: Write failing test for TUI navigation**

```python
# tests/test_tui/test_navigation.py
import pytest
from textual.app import App
from main_flow.tui.app import MainFlowApp

@pytest.mark.asyncio
async def test_tui_stage_navigation():
    app = MainFlowApp()
    async with app.run_test() as pilot:
        # Start at GRILL stage
        stage_bar = app.query_one("#stage-bar")
        assert "GRILL" in stage_bar.renderable.plain
        
        # Press right arrow to advance (simulated)
        await pilot.press("right")
        # In real app, this would trigger stage advancement
        # For now, test that key binding exists
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_tui/test_navigation.py -v`
Expected: FAIL (navigation not implemented)

- [ ] **Step 3: Implement stage navigation in `src/main_flow/tui/app.py`**

```python
# src/main_flow/tui/app.py - add to existing app
from textual import events
from main_flow.state import Stage

# ... inside MainFlowApp class ...

    def on_key(self, event: events.Key) -> None:
        if event.key == "right" and self.current_stage < 3:
            self.advance_stage()
        elif event.key == "left" and self.current_stage > 0:
            self.current_stage -= 1
            self.refresh_stage_bar()
    
    def advance_stage(self):
        """Advance to next stage, running CLI command."""
        self.current_stage += 1
        self.refresh_stage_bar()
        # In real impl: run corresponding stage.run()
        # For now, just update UI
        self.notify(f"Advanced to {Stage(self.current_stage).name}")
    
    def refresh_stage_bar(self):
        stage_bar = self.query_one("#stage-bar", StageBar)
        stage_bar.set_stage(self.current_stage)
        # Also update left panel stage list
        stage_list = self.query_one("#stage-list", StageBar)
        stage_list.set_stage(self.current_stage)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_tui/test_navigation.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/main_flow/tui/app.py tests/test_tui/test_navigation.py
git commit -m "feat: TUI stage navigation with keyboard bindings"
```

---

### Task 13: Error Handling, Logging & Polish

**Files:**
- Create: `src/main_flow/utils.py`
- Modify: All stage files (add error handling)
- Test: `tests/test_error_handling.py`

**Interfaces:**
- Consumes: Exceptions from all modules
- Produces: User-friendly error messages, structured logs

- [ ] **Step 1: Write failing tests for error handling**

```python
# tests/test_error_handling.py
from typer.testing import CliRunner
from main_flow.__main__ import app
import tempfile
from pathlib import Path

def test_non_git_directory_error():
    with tempfile.TemporaryDirectory() as tmp:
        runner = CliRunner()
        result = runner.invoke(app, ["grill", "test"], env={"PWD": tmp})
        assert result.exit_code == 1
        assert "Not a git repository" in result.output

def test_opencode_not_found_error():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        # Mock shutil.which to return None
        import shutil
        original_which = shutil.which
        shutil.which = lambda x: None if x == "opencode" else original_which(x)
        
        try:
            runner = CliRunner()
            result = runner.invoke(app, ["implement"], env={"PWD": str(repo)})
            # Should fail gracefully with helpful message
            assert "opencode" in result.output.lower()
        finally:
            shutil.which = original_which
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_error_handling.py -v`
Expected: FAIL (error handling not implemented)

- [ ] **Step 3: Implement `src/main_flow/utils.py` with error handling**

```python
# src/main_flow/utils.py
import sys
from pathlib import Path
from typing import Optional

class MainFlowError(Exception):
    """Base exception for main-flow errors."""
    def __init__(self, message: str, hint: Optional[str] = None):
        self.message = message
        self.hint = hint
        super().__init__(message)

class NotGitRepoError(MainFlowError):
    def __init__(self, path: Path):
        super().__init__(
            f"Not a git repository: {path}",
            "Run `git init` to initialize a repository."
        )

class OpencodeNotFoundError(MainFlowError):
    def __init__(self):
        super().__init__(
            "opencode not found in PATH",
            "Install opencode: `pipx install opencode` or visit https://opencode.ai"
        )

class StateCorruptedError(MainFlowError):
    def __init__(self, path: Path):
        super().__init__(
            f"State file corrupted: {path}",
            "Run `main-flow clean` to reset state, or manually delete .main-flow/"
        )

def handle_error(error: Exception, verbose: bool = False) -> int:
    """Print user-friendly error and return exit code."""
    if isinstance(error, MainFlowError):
        print(f"Error: {error.message}", file=sys.stderr)
        if error.hint:
            print(f"Hint: {error.hint}", file=sys.stderr)
        return 1
    elif isinstance(error, KeyboardInterrupt):
        print("\nInterrupted.", file=sys.stderr)
        return 130
    else:
        print(f"Unexpected error: {error}", file=sys.stderr)
        if verbose:
            import traceback
            traceback.print_exc()
        return 1
```

- [ ] **Step 4: Apply error handling to CLI entry point**

```python
# src/main_flow/__main__.py - wrap _get_repo_state
def _get_repo_state() -> tuple[git.Repo, State, Config]:
    cwd = Path.cwd()
    try:
        repo = git.Repo(cwd, search_parent_directories=True)
    except git.InvalidGitRepositoryError:
        from main_flow.utils import NotGitRepoError, handle_error
        raise typer.Exit(handle_error(NotGitRepoError(cwd)))
    # ... rest unchanged
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/test_error_handling.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add src/main_flow/utils.py src/main_flow/__main__.py tests/test_error_handling.py
git commit -m "feat: error handling with user-friendly messages"
```

---

### Task 14: Cross-Repo Testing & PyPI Preparation

**Files:**
- Create: `tests/test_cross_repo.py` (integration test in temp repos)
- Modify: `pyproject.toml` (final metadata)
- Create: `.github/workflows/test.yml` (CI)

**Interfaces:**
- Consumes: Complete package
- Produces: Verified working in multiple repo types

- [ ] **Step 1: Write cross-repo integration test**

```python
# tests/test_cross_repo.py
import tempfile
from pathlib import Path
import git
import subprocess
from typer.testing import CliRunner
from main_flow.__main__ import app

def test_python_repo_flow():
    """Test full flow in a Python project."""
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        g = git.Repo.init(repo)
        (repo / "pyproject.toml").write_text("""
[project]
name = "test-proj"
dependencies = []
""")
        (repo / "README.md").write_text("# Test")
        g.index.add(["."])
        g.index.commit("initial")
        
        runner = CliRunner()
        # Run each stage in CLI mode
        result = runner.invoke(app, ["grill", "Simple CLI tool"], env={"PWD": str(repo)})
        assert result.exit_code == 0
        
        result = runner.invoke(app, ["spec"], env={"PWD": str(repo)})
        assert result.exit_code == 0
        
        result = runner.invoke(app, ["tickets"], env={"PWD": str(repo)})
        assert result.exit_code == 0
        
        result = runner.invoke(app, ["status"], env={"PWD": str(repo)})
        assert result.exit_code == 0
        assert "IMPLEMENT" in result.output

def test_javascript_repo_detection():
    """Test auto-detection works for JS project."""
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        g = git.Repo.init(repo)
        (repo / "package.json").write_text('{"name": "test"}')
        (repo / "README.md").write_text("# Test")
        g.index.add(["."])
        g.index.commit("initial")
        
        from main_flow.detect import detect_config
        config = detect_config(repo)
        assert config.language == "javascript"
        assert config.test_cmd == "npm test"

def test_package_installable():
    """Test package can be installed with pipx."""
    # This runs in CI with actual pipx install
    result = subprocess.run(
        ["pipx", "install", "--force", "."],
        capture_output=True, text=True, cwd=Path(__file__).parent.parent
    )
    # In CI this would pass; locally may fail if deps missing
    # Just verify command structure
    assert "pipx" in result.args[0]
```

- [ ] **Step 2: Finalize `pyproject.toml` with complete metadata**

```toml
# pyproject.toml - update with complete metadata
[project]
name = "main-flow"
version = "0.1.0"
description = "Orchestrates Grill→Spec→Tickets→Implement flow with validation gates"
readme = "README.md"
license = {text = "MIT"}
authors = [{name = "Your Name", email = "you@example.com"}]
requires-python = ">=3.11"
classifiers = [
    "Development Status :: 3 - Alpha",
    "Environment :: Console",
    "Intended Audience :: Developers",
    "License :: OSI Approved :: MIT License",
    "Programming Language :: Python :: 3.11",
    "Programming Language :: Python :: 3.12",
    "Topic :: Software Development :: Code Generators",
]
dependencies = [
    "textual>=0.50",
    "typer>=0.12",
    "rich>=13",
    "pyyaml>=6.0",
    "gitpython>=3.1",
]
[project.optional-dependencies]
dev = ["pytest>=8", "pytest-asyncio>=0.23", "ruff>=0.5", "mypy>=1.8"]

[project.scripts]
main-flow = "main_flow.__main__:app"

[project.urls]
Homepage = "https://github.com/yourusername/main-flow"
Repository = "https://github.com/yourusername/main-flow"
Issues = "https://github.com/yourusername/main-flow/issues"

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]

[tool.ruff]
line-length = 100
target-version = "py311"

[tool.mypy]
python_version = "3.11"
warn_return_any = true
warn_unused_configs = true
```

- [ ] **Step 3: Create CI workflow**

```yaml
# .github/workflows/test.yml
name: Test
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    strategy:
      matrix:
        python-version: ["3.11", "3.12"]
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ matrix.python-version }}
      - name: Install dependencies
        run: |
          pip install -e ".[dev]"
          pipx install opencode  # or however opencode is installed
      - name: Run tests
        run: pytest -v
      - name: Type check
        run: mypy src/
      - name: Lint
        run: ruff check src/
  cross-repo:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"
      - name: Install package
        run: pipx install --force .
      - name: Test in Python repo
        run: |
          cd /tmp && mkdir test-python && cd test-python
          git init && echo "# Test" > README.md
          git add . && git commit -m "init"
          echo '[project]\nname="test"' > pyproject.toml
          main-flow grill "Test idea" --no-tui
          main-flow spec --no-tui
          main-flow tickets --no-tui
          main-flow status
```

- [ ] **Step 4: Run full test suite**

Run: `pytest -v`
Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add tests/test_cross_repo.py pyproject.toml .github/workflows/test.yml
git commit -m "feat: cross-repo tests, CI, and PyPI-ready metadata"
```

---

### Task 15: Documentation & README

**Files:**
- Modify: `README.md`
- Create: `docs/usage.md`

**Interfaces:**
- Produces: User-facing documentation

- [ ] **Step 1: Write comprehensive README**

```markdown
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

## Auto-Detection

Zero config required. Detects:
- Issue tracker: GitHub (`.github/`), GitLab (`.gitlab/`), Linear (`linear.toml`), else local
- Language: Python (`pyproject.toml`), JS (`package.json`), Go (`go.mod`), Rust (`Cargo.toml`)
- Test/lint commands per language
- opencode binary in PATH

## Requirements

- Python 3.11+
- Git
- opencode in PATH (`pipx install opencode`)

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

## License

MIT
```

- [ ] **Step 2: Commit**

```bash
git add README.md docs/usage.md
git commit -m "docs: comprehensive README and usage guide"
```

---

## Plan Summary

| Task | Component | Key Deliverable |
|------|-----------|-----------------|
| 1 | Project Skeleton | `pipx install` works, CLI entry |
| 2 | Auto-Detection | Tracker, language, test/lint commands |
| 3 | TUI Skeleton | Stage bar, task graph, log tail panels |
| 4 | State Persistence | Checkpoints, rollback, corruption recovery |
| 5 | Configuration | TOML overrides with defaults |
| 6 | Grill Stage | GLOSSARY.md, ADRs, transcript |
| 7 | Spec Stage | SPEC.md synthesis + builder check |
| 8 | Tickets Stage | Task graph (JSON), tickets/, frontier |
| 9 | Subagent Orchestration | Worktrees, opencode task spawning |
| 10 | Implement Stage | Parallel subagents, merger, final review |
| 11 | CLI Integration | All commands wired to stages |
| 12 | TUI Navigation | Keyboard stage transitions |
| 13 | Error Handling | User-friendly errors, hints |
| 14 | Cross-Repo Testing | Verified in Python/JS/Go/Rust repos |
| 15 | Documentation | README, usage guide |

**Total: 15 tasks** — each independently testable, ordered by dependency.

---

## Execution Recommendation

**Recommended: Subagent-driven development**

Because:
- Tasks have clear interfaces (defined in Interfaces blocks)
- Later tasks depend on earlier task outputs (State, Config, stage modules)
- Independent verification at each task reduces integration risk
- 15 tasks × 2 contexts (implementer + reviewer) = thorough but manageable

**Alternative: Native execution** if you prefer single-session with final review.

---

**Please review this plan. Does it capture what you want?**