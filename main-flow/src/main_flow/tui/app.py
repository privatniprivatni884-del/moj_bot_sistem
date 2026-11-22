# src/main_flow/tui/app.py
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Footer, Header, Static

from main_flow.tui.widgets.log_tail import LogTail
from main_flow.tui.widgets.stage_bar import StageBar
from main_flow.tui.widgets.task_graph import TaskGraph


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

    def on_mount(self) -> None:
        self.title = "main-flow"
        self.sub_title = "Grill → Spec → Tickets → Implement"

    def action_focus_left(self) -> None:
        self.query_one("#left-panel").focus()

    def action_focus_right(self) -> None:
        self.query_one("#right-panel").focus()

    def action_pause(self) -> None:
        self.notify("Paused. Press 'p' to resume.", severity="warning")
