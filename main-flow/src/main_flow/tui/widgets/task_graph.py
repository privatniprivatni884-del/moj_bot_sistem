# src/main_flow/tui/widgets/task_graph.py
import json
from pathlib import Path

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import Tree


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
            if hasattr(self.app, "state") and hasattr(self.app.state, "repo_root"):
                self.state_path = self.app.state.repo_root

        if self.state_path is None:
            self._tree.root.add_leaf("No task graph yet. Run Tickets stage.")
            return

        graph_path = self.state_path / ".main-flow" / "task-graph.json"
        if not graph_path.exists():
            self._tree.root.add_leaf("No task graph yet. Run Tickets stage.")
            return

        graph = json.loads(graph_path.read_text())
        self._tree.clear()

        # Build tree from graph (show dependencies as nested)
        node_map = {n["id"]: n for n in graph["nodes"]}
        children = {n["id"]: [] for n in graph["nodes"]}
        for e in graph["edges"]:
            children[e["from"]].append(e["to"])

        # Find roots (no incoming edges)
        has_parent = {e["to"] for e in graph["edges"]}
        roots = [n["id"] for n in graph["nodes"] if n["id"] not in has_parent]

        for root_id in roots:
            self._add_node(self._tree.root, root_id, node_map, children, graph)

        self._tree.root.expand_all()

    def _add_node(self, parent, node_id, node_map, children, graph):
        node = node_map[node_id]
        status_icon = {"pending": "○", "ready": "▸", "running": "◉", "done": "✓"}.get(node.get("status", "pending"), "?")
        label = f"{status_icon} {node_id}: {node['title']}"
        tree_node = parent.add(label)
        tree_node.data = node_id

        for child_id in children.get(node_id, []):
            self._add_node(tree_node, child_id, node_map, children, graph)

    def set_state_path(self, state_path: Path):
        """Update the state path and refresh."""
        self.state_path = state_path
        self.refresh_graph()
