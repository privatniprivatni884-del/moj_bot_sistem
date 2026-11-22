# src/main_flow/tui/screens/tickets_screen.py
import json

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import Button, RichLog, Static, Tree


class TicketsScreen(Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.tickets_tree = Tree("Tickets")
        self.ticket_detail = RichLog(id="ticket-detail", markup=True)

    def compose(self) -> ComposeResult:
        yield Vertical(
            Static("TICKETS STAGE - Task Graph & Tickets", classes="title"),
            Horizontal(
                Vertical(
                    Static("Task Graph", classes="panel-title"),
                    self.tickets_tree,
                    classes="left-panel"
                ),
                Vertical(
                    Static("Ticket Detail", classes="panel-title"),
                    self.ticket_detail,
                    classes="right-panel"
                ),
                classes="tickets-container"
            ),
            Horizontal(
                Button("Back to Spec", id="back-btn", variant="default"),
                Button("Approve & Continue to Implement", id="approve-btn", variant="primary"),
                classes="button-bar"
            ),
            classes="tickets-screen"
        )

    def on_mount(self):
        self.refresh_tickets()

    def refresh_tickets(self):
        if not hasattr(self.app, "repo_root") or self.app.repo_root is None:
            self.tickets_tree.root.add_leaf("[dim]No repo root set[/dim]")
            return

        graph_path = self.app.repo_root / ".main-flow" / "task-graph.json"
        if not graph_path.exists():
            self.tickets_tree.root.add_leaf("[dim]No task graph yet. Run Tickets stage.[/dim]")
            return

        graph = json.loads(graph_path.read_text())
        self.tickets_tree.clear()

        # Build tree from graph (show dependencies as nested)
        node_map = {n["id"]: n for n in graph["nodes"]}
        children = {n["id"]: [] for n in graph["nodes"]}
        for e in graph["edges"]:
            children[e["from"]].append(e["to"])

        # Find roots (no incoming edges)
        has_parent = {e["to"] for e in graph["edges"]}
        roots = [n["id"] for n in graph["nodes"] if n["id"] not in has_parent]

        for root_id in roots:
            self._add_node(self.tickets_tree.root, root_id, node_map, children, graph)

        self.tickets_tree.root.expand_all()

    def _add_node(self, parent, node_id, node_map, children, graph):
        node = node_map[node_id]
        status_icon = {"pending": "○", "ready": "▸", "running": "◉", "done": "✓"}.get(node.get("status", "pending"), "?")
        label = f"{status_icon} {node_id}: {node['title']}"
        tree_node = parent.add(label)
        tree_node.data = node_id

        for child_id in children.get(node_id, []):
            self._add_node(tree_node, child_id, node_map, children, graph)

    def on_tree_node_selected(self, event: Tree.NodeSelected) -> None:
        node_id = event.node.data
        if node_id:
            self.show_ticket_detail(node_id)

    def show_ticket_detail(self, ticket_id: str):
        if not hasattr(self.app, "repo_root") or self.app.repo_root is None:
            return

        ticket_path = self.app.repo_root / "tickets" / f"{ticket_id}.md"
        if ticket_path.exists():
            content = ticket_path.read_text()
            self.ticket_detail.clear()
            self.ticket_detail.write(content)
        else:
            self.ticket_detail.clear()
            self.ticket_detail.write(f"[dim]Ticket file not found: {ticket_id}.md[/dim]")

    def on_button_pressed(self, event: Button.Pressed):
        if event.button.id == "approve-btn":
            if not hasattr(self.app, "advance_stage"):
                self.ticket_detail.write("[red]Error: Cannot advance stage - app interface missing.[/red]")
                return
            self.app.advance_stage()
        elif event.button.id == "back-btn":
            if hasattr(self.app, "go_back_stage"):
                self.app.go_back_stage()
            else:
                self.ticket_detail.write("[dim]Returning to Spec stage...[/dim]")
