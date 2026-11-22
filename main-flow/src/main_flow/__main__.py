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
