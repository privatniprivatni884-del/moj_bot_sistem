# src/main_flow/stages/base.py
from abc import ABC, abstractmethod

from main_flow.config import Config
from main_flow.state import State


class StageBase(ABC):
    def __init__(self, state: State, config: Config):
        self.state = state
        self.config = config

    @abstractmethod
    def run(self, *args, **kwargs) -> bool:
        """Run the stage. Returns True if gate passes, False otherwise."""
        pass

    def gate_passed(self) -> bool:
        """Validation gate - override in subclass."""
        return True

    def checkpoint(self, name: str):
        self.state.checkpoint(name)
