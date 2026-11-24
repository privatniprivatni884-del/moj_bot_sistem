# src/main_flow/tui/widgets/log_tail.py
from textual.widgets import RichLog


class LogTail(RichLog):
    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.wrap = True
        self.markup = True
