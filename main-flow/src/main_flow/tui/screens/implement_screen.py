# src/main_flow/tui/screens/implement_screen.py
"""TUI screen for the Implement stage - shows parallel subagent execution."""

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import Button, DataTable, RichLog, Static

from main_flow.tui.widgets.task_graph import TaskGraph
from main_flow.tui.widgets.task_graph_utils import load_task_graph


class ImplementScreen(Screen):
    """Screen for monitoring parallel implementer subagents."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.task_graph = TaskGraph(id="task-graph")
        self.subagent_table = DataTable(id="subagent-table")
        self.log_tail = RichLog(id="subagent-logs", markup=True, auto_scroll=True)
        # Pause/Resume functionality requires orchestrator integration (not yet implemented)
        # Buttons are disabled until orchestrator supports pause/resume signaling
        self._pause_resume_enabled = False

    def compose(self) -> ComposeResult:
        yield Vertical(
            Static("IMPLEMENT STAGE - Parallel Subagents", classes="title"),
            Horizontal(
                Vertical(
                    Static("Task Graph", classes="panel-title"),
                    self.task_graph,
                    classes="left-panel"
                ),
                Vertical(
                    Static("Active Subagents", classes="panel-title"),
                    self.subagent_table,
                    classes="center-panel"
                ),
                Vertical(
                    Static("Subagent Logs", classes="panel-title"),
                    self.log_tail,
                    classes="right-panel"
                ),
                classes="implement-container"
            ),
            Horizontal(
                Button("Pause", id="pause-btn", variant="warning", disabled=not self._pause_resume_enabled),
                Button("Resume", id="resume-btn", variant="success", disabled=not self._pause_resume_enabled),
                Button("Back to Tickets", id="back-btn", variant="default"),
                classes="button-bar"
            ),
            classes="implement-screen"
        )

    def on_mount(self):
        self._setup_table()
        self.refresh_implement()

    def _setup_table(self):
        self.subagent_table.add_columns("Ticket", "Status", "Worktree", "PID", "Log")

    def refresh_implement(self):
        """Refresh task graph and subagent status."""
        if not hasattr(self.app, "repo_root") or self.app.repo_root is None:
            self.task_graph._tree.root.add_leaf("[dim]No repo root set[/dim]")
            return

        # Refresh task graph
        graph_path = self.app.repo_root / ".main-flow" / "task-graph.json"
        graph = load_task_graph(graph_path)
        if graph is None:
            self.task_graph._tree.root.add_leaf("[dim]No task graph yet. Run Tickets stage.[/dim]")
        else:
            from main_flow.tui.widgets.task_graph_utils import populate_tree_from_graph
            populate_tree_from_graph(self.task_graph._tree, graph)

        # Refresh subagent status from done files and logs
        self._refresh_subagent_table()

    def _refresh_subagent_table(self):
        """Populate subagent table with current status."""
        self.subagent_table.clear()

        if not hasattr(self.app, "repo_root") or self.app.repo_root is None:
            return

        done_dir = self.app.repo_root / ".main-flow" / "done"
        log_dir = self.app.repo_root / ".main-flow" / "subagent-logs"
        worktree_base = self.app.repo_root / ".main-flow" / "worktrees"

        if not done_dir.exists() and not log_dir.exists():
            return

        # Collect all ticket IDs from done files and logs
        ticket_ids = set()
        if done_dir.exists():
            ticket_ids.update(f.stem for f in done_dir.glob("*.json"))
        if log_dir.exists():
            ticket_ids.update(f.stem for f in log_dir.glob("*.log"))

        for ticket_id in sorted(ticket_ids):
            done_file = done_dir / f"{ticket_id}.json"
            log_file = log_dir / f"{ticket_id}.log"

            if done_file.exists():
                import json
                try:
                    data = json.loads(done_file.read_text())
                    status = "done" if data.get("tests_passed") and data.get("review_verdict") == "clean" else "failed"
                    status_display = f"[green]{status}[/green]" if status == "done" else f"[red]{status}[/red]"
                except Exception:
                    status_display = "[yellow]unknown[/yellow]"
            elif log_file.exists():
                status_display = "[blue]running[/blue]"
            else:
                status_display = "[dim]pending[/dim]"

            # Worktree path derived from base directory (not hardcoded)
            worktree_path = worktree_base / f"ticket-{ticket_id.lower()}"
            worktree = str(worktree_path.relative_to(self.app.repo_root)) if worktree_path.exists() else "[dim]N/A[/dim]"

            # PID placeholder - requires process tracker integration (not yet implemented)
            pid = "N/A"
            log_preview = ""
            if log_file.exists():
                try:
                    lines = log_file.read_text().strip().split("\n")
                    log_preview = lines[-1][:50] if lines else ""
                except Exception:
                    pass

            self.subagent_table.add_row(ticket_id, status_display, worktree, pid, log_preview)

    def on_tree_node_selected(self, event) -> None:
        """Show ticket detail when node selected."""
        node_id = event.node.data
        if node_id:
            self.show_ticket_detail(node_id)

    def show_ticket_detail(self, ticket_id: str):
        """Display ticket detail in logs panel."""
        if not hasattr(self.app, "repo_root") or self.app.repo_root is None:
            return

        ticket_path = self.app.repo_root / "tickets" / f"{ticket_id}.md"
        if ticket_path.exists():
            content = ticket_path.read_text()
            self.log_tail.clear()
            self.log_tail.write(content)
        else:
            self.log_tail.clear()
            self.log_tail.write(f"[dim]Ticket file not found: {ticket_id}.md[/dim]")

    def on_button_pressed(self, event: Button.Pressed):
        if event.button.id == "back-btn":
            if hasattr(self.app, "go_back_stage"):
                self.app.go_back_stage()
            else:
                self.log_tail.write("[dim]Returning to Tickets stage...[/dim]")
        elif event.button.id == "pause-btn":
            self.log_tail.write("[yellow]Pause requested - orchestrator integration not yet implemented[/yellow]")
        elif event.button.id == "resume-btn":
            self.log_tail.write("[green]Resume requested - orchestrator integration not yet implemented[/green]")
