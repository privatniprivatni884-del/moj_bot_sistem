# src/main_flow/tui/widgets/stage_bar.py
from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.reactive import reactive
from textual.widgets import Static


class StageBar(Horizontal):
    """Top bar showing current stage and progress."""

    STAGES = ["GRILL", "SPEC", "TICKETS", "IMPLEMENT"]
    current_stage: reactive[int] = reactive(0)

    def __init__(self, current_stage: int = 0, **kwargs):
        super().__init__(**kwargs)
        self._stage_items: list[Static] = []
        # Set after _stage_items is initialized to avoid watcher firing early
        self.current_stage = current_stage

    def compose(self) -> ComposeResult:
        for i, stage in enumerate(self.STAGES):
            marker = "▸" if i == self.current_stage else ("✓" if i < self.current_stage else "○")
            style = "bold green" if i == self.current_stage else ("green" if i < self.current_stage else "dim")
            item = Static(f"[{style}]{marker} {stage}[/]", classes="stage-item")
            self._stage_items.append(item)
            yield item
        yield Static("↑ ↓", classes="nav-hint")

    def watch_current_stage(self, old_stage: int, new_stage: int) -> None:
        """Update stage markers when current_stage changes."""
        # _stage_items may not be populated yet during initial mount
        if not self._stage_items:
            return
        for i, item in enumerate(self._stage_items):
            marker = "▸" if i == new_stage else ("✓" if i < new_stage else "○")
            style = "bold green" if i == new_stage else ("green" if i < new_stage else "dim")
            item.update(f"[{style}]{marker} {self.STAGES[i]}[/]")

    def set_stage(self, stage: int) -> None:
        self.current_stage = stage
