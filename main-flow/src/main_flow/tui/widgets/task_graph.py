# src/main_flow/tui/widgets/task_graph.py
from pathlib import Path

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import Tree

from main_flow.tui.widgets.task_graph_utils import (
    load_task_graph,
    populate_tree_from_graph,
)


class TaskGraph(Vertical):
    def __init__(self, state_path: Path = None, **kwargs):
        super().__init__(**kwargs)
        self.state_path = state_path
        self._tree = Tree("Task Graph")

    def compose(self) -> ComposeResult:
        yield self._tree

    def on_mount(self):
        self.refresh_graph()

    def refresh_graph(self):
        if self.state_path is None:
            # Try to find state path from app
            if hasattr(self.app, "repo_root"):
                self.state_path = self.app.repo_root

        if self.state_path is None:
            self._tree.root.add_leaf("No task graph yet. Run Tickets stage.")
            return

        graph_path = self.state_path / ".main-flow" / "task-graph.json"
        graph = load_task_graph(graph_path)
        if graph is None:
            self._tree.root.add_leaf("No task graph yet. Run Tickets stage.")
            return

        populate_tree_from_graph(self._tree, graph)

    def set_state_path(self, state_path: Path):
        """Update the state path and refresh."""
        self.state_path = state_path
        self.refresh_graph()
