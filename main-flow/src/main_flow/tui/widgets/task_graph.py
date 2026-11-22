# src/main_flow/tui/widgets/task_graph.py
from textual.widgets import Static


class TaskGraph(Static):
    def compose(self):
        yield Static("Task graph will appear here after Tickets stage")
