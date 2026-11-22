# src/main_flow/tui/widgets/stage_bar.py
from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widgets import Static


class StageBar(Static):
    """Top bar showing current stage and progress."""

    STAGES = ["GRILL", "SPEC", "TICKETS", "IMPLEMENT"]

    def __init__(self, current_stage: int = 0, **kwargs):
        super().__init__(**kwargs)
        self.current_stage = current_stage

    def compose(self) -> ComposeResult:
        with Horizontal():
            for i, stage in enumerate(self.STAGES):
                marker = "▸" if i == self.current_stage else ("✓" if i < self.current_stage else "○")
                style = "bold green" if i == self.current_stage else ("green" if i < self.current_stage else "dim")
                yield Static(f"[{style}]{marker} {stage}[/]", classes="stage-item")
            yield Static("↑ ↓", classes="nav-hint")

    def set_stage(self, stage: int) -> None:
        self.current_stage = stage
        self.refresh()
