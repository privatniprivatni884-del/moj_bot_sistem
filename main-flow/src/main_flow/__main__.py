# src/main_flow/__main__.py
import shutil
from pathlib import Path

import git
import typer

from main_flow import __version__
from main_flow.config import load_config
from main_flow.detect import detect_config
from main_flow.stages.grill import GrillStage
from main_flow.stages.implement import ImplementStage
from main_flow.stages.spec import SpecStage
from main_flow.stages.tickets import TicketsStage
from main_flow.state import Stage, State
from main_flow.utils import (
    NotGitRepoError,
    OpencodeNotFoundError,
    StateCorruptedError,
    handle_error,
)

app = typer.Typer(
    name="main-flow",
    help="Orchestrates Grill → Spec → Tickets → Implement pipeline",
    add_completion=False,
    no_args_is_help=True,
)


def _get_repo_state() -> tuple[git.Repo, State, load_config]:
    """Get repo, state, config for current directory."""
    cwd = Path.cwd()
    try:
        repo = git.Repo(cwd, search_parent_directories=True)
    except git.InvalidGitRepositoryError:
        raise typer.Exit(handle_error(NotGitRepoError(cwd)))

    repo_root = Path(repo.working_tree_dir)
    detected = detect_config(repo_root)
    config = load_config(repo_root, detected)

    # Check for opencode availability
    if detected.opencode_path == "opencode" and shutil.which("opencode") is None:
        raise typer.Exit(handle_error(OpencodeNotFoundError()))

    try:
        state = State.load(repo_root)
    except Exception:
        state_path = repo_root / ".main-flow" / "state.json"
        if state_path.exists():
            raise typer.Exit(handle_error(StateCorruptedError(state_path)))
        raise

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
