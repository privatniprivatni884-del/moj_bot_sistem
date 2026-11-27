# src/main_flow/tui/screens/tickets_screen.py
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import Button, RichLog, Static

from main_flow.tui.widgets.task_graph import TaskGraph
from main_flow.tui.widgets.task_graph_utils import load_task_graph


class TicketsScreen(Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.task_graph = TaskGraph(id="task-graph")
        self.ticket_detail = RichLog(id="ticket-detail", markup=True)

    def compose(self) -> ComposeResult:
        yield Vertical(
            Static("TICKETS STAGE - Task Graph & Tickets", classes="title"),
            Horizontal(
                Vertical(
                    Static("Task Graph", classes="panel-title"),
                    self.task_graph,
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
            # Use the task graph widget's tree to show the message
            self.task_graph._tree.root.add_leaf("[dim]No repo root set[/dim]")
            return

        graph_path = self.app.repo_root / ".main-flow" / "task-graph.json"
        graph = load_task_graph(graph_path)
        if graph is None:
            self.task_graph._tree.root.add_leaf("[dim]No task graph yet. Run Tickets stage.[/dim]")
            return

        # Use the shared utility to populate the tree
        from main_flow.tui.widgets.task_graph_utils import populate_tree_from_graph
        populate_tree_from_graph(self.task_graph._tree, graph)

    def on_tree_node_selected(self, event) -> None:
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
