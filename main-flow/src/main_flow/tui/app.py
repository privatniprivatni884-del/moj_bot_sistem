# src/main_flow/tui/app.py
from pathlib import Path

from textual import events
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Footer, Header, Static

from main_flow.tui.widgets.log_tail import LogTail
from main_flow.tui.widgets.stage_bar import StageBar
from main_flow.tui.widgets.task_graph import TaskGraph


class MainFlowApp(App):
    CSS_PATH = "styles.tcss"
    BINDINGS = [
        ("q", "action_quit", "Quit"),
        ("p", "action_pause", "Pause"),
        ("?", "action_help", "Help"),
    ]

    STAGE_NAMES = ["GRILL", "SPEC", "TICKETS", "IMPLEMENT"]

    def __init__(self, repo_root: Path = None, **kwargs):
        super().__init__(**kwargs)
        self.current_stage = 0  # 0=GRILL, 1=SPEC, 2=TICKETS, 3=IMPLEMENT
        self.repo_root = repo_root

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield StageBar(id="stage-bar", current_stage=self.current_stage)
        with Horizontal():
            with Vertical(id="left-panel"):
                yield Static("STAGES", classes="panel-title")
                yield StageBar(id="stage-list", current_stage=self.current_stage)
            with Vertical(id="right-panel"):
                yield Static("TASK GRAPH", classes="panel-title")
                yield TaskGraph(id="task-graph", state_path=self.repo_root)
                yield Static("SUBAGENT LOGS", classes="panel-title")
                yield LogTail(id="log-tail")
        yield Footer()

    def on_mount(self) -> None:
        self.title = "main-flow"
        self.sub_title = "Grill → Spec → Tickets → Implement"

    def on_key(self, event: events.Key) -> None:
        """Handle keyboard navigation between stages and focus cycling."""
        # Focus cycling with Tab / Shift+Tab
        if event.key == "tab":
            self.screen.focus_next()
            event.stop()
        elif event.key == "shift+tab":
            self.screen.focus_previous()
            event.stop()
        # Stage navigation with left/right arrows
        elif event.key == "right" and self.current_stage < len(self.STAGE_NAMES) - 1:
            self.advance_stage()
            event.stop()
        elif event.key == "left" and self.current_stage > 0:
            self.go_back_stage()
            event.stop()

    def action_pause(self) -> None:
        self.notify("Paused. Press 'p' to resume.", severity="warning")

    def advance_stage(self) -> None:
        """Advance to the next stage, update stage bars, and refresh."""
        if self.current_stage < len(self.STAGE_NAMES) - 1:
            self.current_stage += 1
            self._update_stage_bars()
            self._refresh_for_stage()

    def go_back_stage(self) -> None:
        """Go back to the previous stage, update stage bars, and refresh."""
        if self.current_stage > 0:
            self.current_stage -= 1
            self._update_stage_bars()
            self._refresh_for_stage()

    def _update_stage_bars(self) -> None:
        """Update all StageBar widgets with the current stage."""
        for stage_bar in self.query(StageBar):
            stage_bar.current_stage = self.current_stage
            stage_bar.refresh()

    def _refresh_for_stage(self) -> None:
        """Refresh stage-specific widgets."""
        if self.current_stage == 2:  # TICKETS stage
            task_graph = self.query_one("#task-graph", TaskGraph)
            task_graph.refresh_graph()
        self.notify(f"Stage: {self.STAGE_NAMES[self.current_stage]}", severity="information")
