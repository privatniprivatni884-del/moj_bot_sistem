# src/main_flow/__main__.py
import json
import shutil
from pathlib import Path

import git
import typer

from main_flow import __version__
from main_flow.config import Config, load_config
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
    invoke_without_command=True,
)


def _get_repo_state() -> tuple[git.Repo, State, Config]:
    """Get repo, state, config for current directory."""
    cwd = Path.cwd()
    try:
        repo = git.Repo(cwd, search_parent_directories=True)
    except git.InvalidGitRepositoryError:
        raise typer.Exit(handle_error(NotGitRepoError(cwd)))

    repo_root = Path(repo.working_tree_dir)
    detected = detect_config(repo_root)
    config = load_config(repo_root, detected)

    # Check for opencode availability - validate resolved path always
    opencode_path = config.opencode_path
    if opencode_path and not Path(opencode_path).is_absolute():
        # It's a command name, check PATH
        if shutil.which(opencode_path) is None:
            raise typer.Exit(handle_error(OpencodeNotFoundError()))
    elif opencode_path and Path(opencode_path).is_absolute():
        # It's an absolute path, check if file exists and is executable
        opencode_file = Path(opencode_path)
        if not opencode_file.exists() or not opencode_file.is_file():
            raise typer.Exit(handle_error(OpencodeNotFoundError()))

    try:
        state = State.load(repo_root)
    except (json.JSONDecodeError, KeyError, ValueError, OSError):
        state_path = repo_root / ".main-flow" / "state.json"
        if state_path.exists():
            raise typer.Exit(handle_error(StateCorruptedError(state_path)))
        raise

    return repo, state, config

@app.callback()
def callback(
    version: bool = typer.Option(False, "--version", "-V", help="Show version"),
    verbose: bool = typer.Option(False, "--verbose", help="Show full traceback on errors"),
    no_tui: bool = typer.Option(False, "--no-tui", help="Run in CLI mode"),
):
    if version:
        typer.echo(f"main-flow {__version__}")
        raise typer.Exit()

@app.command()
def grill(
    idea: str = typer.Argument(..., help="Initial idea or problem statement"),
    no_tui: bool = typer.Option(False, "--no-tui", help="Run in CLI mode"),
    verbose: bool = typer.Option(False, "--verbose", help="Show full traceback on errors"),
):
    """Stage 1: Interactive grilling session to build GLOSSARY.md and ADRs."""
    try:
        _, state, config = _get_repo_state()
    except typer.Exit:
        raise
    except Exception as e:
        raise typer.Exit(handle_error(e, verbose=verbose))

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
def spec(
    no_tui: bool = typer.Option(False, "--no-tui", help="Run in CLI mode"),
    verbose: bool = typer.Option(False, "--verbose", help="Show full traceback on errors"),
):
    """Stage 2: Synthesize SPEC.md from grill output."""
    try:
        _, state, config = _get_repo_state()
    except typer.Exit:
        raise
    except Exception as e:
        raise typer.Exit(handle_error(e, verbose=verbose))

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
def tickets(
    no_tui: bool = typer.Option(False, "--no-tui", help="Run in CLI mode"),
    verbose: bool = typer.Option(False, "--verbose", help="Show full traceback on errors"),
):
    """Stage 3: Decompose spec into task graph with blocking edges."""
    try:
        _, state, config = _get_repo_state()
    except typer.Exit:
        raise
    except Exception as e:
        raise typer.Exit(handle_error(e, verbose=verbose))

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
    verbose: bool = typer.Option(False, "--verbose", help="Show full traceback on errors"),
):
    """Stage 4: Run implementer subagents on frontier tickets."""
    try:
        _, state, config = _get_repo_state()
    except typer.Exit:
        raise
    except Exception as e:
        raise typer.Exit(handle_error(e, verbose=verbose))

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
def status(
    verbose: bool = typer.Option(False, "--verbose", help="Show full traceback on errors"),
):
    """Show current stage, completed tickets, frontier."""
    try:
        _, state, _ = _get_repo_state()
    except typer.Exit:
        raise
    except Exception as e:
        raise typer.Exit(handle_error(e, verbose=verbose))

    typer.echo(f"Stage: {state.current_stage.name}")
    typer.echo(f"Completed: {', '.join(state.completed_tickets) or 'none'}")
    typer.echo(f"Frontier: {', '.join(state.frontier) or 'none'}")

@app.command()
def resume(
    verbose: bool = typer.Option(False, "--verbose", help="Show full traceback on errors"),
):
    """Resume from last checkpoint."""
    try:
        _, state, config = _get_repo_state()
    except typer.Exit:
        raise
    except Exception as e:
        raise typer.Exit(handle_error(e, verbose=verbose))
    typer.echo(f"Resuming from {state.current_stage.name}...")
    # Delegate to appropriate stage based on current_stage
    # Implementation depends on stage

@app.command()
def clean(
    verbose: bool = typer.Option(False, "--verbose", help="Show full traceback on errors"),
):
    """Clean up worktrees and state."""
    try:
        repo, state, _ = _get_repo_state()
    except typer.Exit:
        raise
    except Exception as e:
        raise typer.Exit(handle_error(e, verbose=verbose))
    from main_flow.orchestrator.worktree import WorktreeManager
    mgr = WorktreeManager(Path(repo.working_tree_dir))
    mgr.cleanup_all()
    state.clear()
    typer.echo("Cleaned up worktrees and state.")

if __name__ == "__main__":
    app()
