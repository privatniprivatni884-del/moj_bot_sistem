# src/main_flow/tui/widgets/task_graph.py
from textual.app import ComposeResult
from textual.widgets import Static


class TaskGraph(Static):
    def compose(self) -> ComposeResult:
        yield Static("Task graph will appear here after Tickets stage")
