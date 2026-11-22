# src/main_flow/state.py
import json
import shutil
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path


class Stage(Enum):
    GRILL = 0
    SPEC = 1
    TICKETS = 2
    IMPLEMENT = 3


@dataclass
class State:
    repo_root: Path
    current_stage: Stage = Stage.GRILL
    completed_tickets: list[str] = field(default_factory=list)
    frontier: list[str] = field(default_factory=list)
    grill_transcript: str = ""
    spec_path: str = ""
    task_graph_path: str = ""
    integration_branch: str = ""
    checkpoints: dict[str, dict] = field(default_factory=dict)

    STATE_DIR = ".main-flow"
    STATE_FILE = "state.json"

    @property
    def state_path(self) -> Path:
        return self.repo_root / self.STATE_DIR / self.STATE_FILE

    def save(self):
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        data = asdict(self)
        data["current_stage"] = self.current_stage.value
        data["repo_root"] = str(self.repo_root)
        self.state_path.write_text(json.dumps(data, indent=2))

    @classmethod
    def load(cls, repo_root: Path) -> "State":
        state_path = repo_root / cls.STATE_DIR / cls.STATE_FILE
        if not state_path.exists():
            return cls(repo_root=repo_root)
        try:
            data = json.loads(state_path.read_text())
            data["current_stage"] = Stage(data["current_stage"])
            data["repo_root"] = Path(data["repo_root"])
            return cls(**data)
        except (json.JSONDecodeError, KeyError, ValueError):
            # Corrupted state - return default
            return cls(repo_root=repo_root)

    def checkpoint(self, name: str):
        self.checkpoints[name] = {
            "current_stage": self.current_stage.value,
            "completed_tickets": self.completed_tickets.copy(),
            "frontier": self.frontier.copy(),
            "grill_transcript": self.grill_transcript,
            "spec_path": self.spec_path,
            "task_graph_path": self.task_graph_path,
            "integration_branch": self.integration_branch,
        }
        self.save()

    def rollback(self, name: str):
        if name not in self.checkpoints:
            raise ValueError(f"Checkpoint '{name}' not found")
        data = self.checkpoints[name]
        self.current_stage = Stage(data["current_stage"])
        self.completed_tickets = data["completed_tickets"]
        self.frontier = data["frontier"]
        self.grill_transcript = data["grill_transcript"]
        self.spec_path = data["spec_path"]
        self.task_graph_path = data["task_graph_path"]
        self.integration_branch = data["integration_branch"]
        self.save()

    def clear(self):
        shutil.rmtree(self.repo_root / self.STATE_DIR, ignore_errors=True)
