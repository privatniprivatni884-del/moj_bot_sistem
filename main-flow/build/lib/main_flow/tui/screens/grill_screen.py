# src/main_flow/tui/screens/grill_screen.py
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Button, Input, RichLog, Static


class GrillScreen(Screen):
    def compose(self):
        yield Vertical(
            Static("GRILL STAGE - Interview Session", classes="title"),
            RichLog(id="transcript", markup=True),
            Input(placeholder="Your answer...", id="answer-input"),
            Button("Send", id="send-btn", variant="primary"),
            classes="grill-container"
        )

    def on_mount(self):
        self.query_one("#answer-input").focus()

    def on_button_pressed(self, event: Button.Pressed):
        if event.button.id == "send-btn":
            answer = self.query_one("#answer-input").value
            if answer.strip():
                self.query_one("#transcript").write(f"[bold]You:[/] {answer}")
                self.query_one("#answer-input").value = ""
                # In real impl: send to grill subagent, get next question
                self.query_one("#transcript").write("[dim]Agent: Next question...[/dim]")
