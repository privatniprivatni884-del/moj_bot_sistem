# src/main_flow/tui/screens/spec_screen.py
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Button, RichLog, Static


class SpecScreen(Screen):
    def compose(self):
        yield Vertical(
            Static("SPEC STAGE - Specification Review", classes="title"),
            RichLog(id="spec-content", markup=True),
            Button("Approve & Continue to Tickets", id="approve-btn", variant="primary"),
            Button("Request Changes", id="changes-btn", variant="warning"),
            classes="spec-container"
        )

    def on_mount(self):
        # Load and display SPEC.md
        spec_log = self.query_one("#spec-content")
        try:
            if not hasattr(self.app, "state") or not hasattr(self.app.state, "repo_root"):
                spec_log.write("[red]Error: App state or repo_root not available.[/red]")
                return
            spec_path = self.app.state.repo_root / "SPEC.md"
            if spec_path.exists():
                spec_content = spec_path.read_text()
                spec_log.write(spec_content)
            else:
                spec_log.write("[dim]SPEC.md not found. Run spec synthesis first.[/dim]")
        except Exception as e:
            spec_log.write(f"[red]Error loading spec: {e}[/red]")

    def on_button_pressed(self, event: Button.Pressed):
        if event.button.id == "approve-btn":
            if not hasattr(self.app, "advance_stage"):
                self.query_one("#spec-content").write("[red]Error: Cannot advance stage - app interface missing.[/red]")
                return
            self.app.advance_stage()
        elif event.button.id == "changes-btn":
            self.query_one("#spec-content").write("\n[dim]Change request noted. Returning to grill...[/dim]")
            # In real impl: transition back to grill stage
