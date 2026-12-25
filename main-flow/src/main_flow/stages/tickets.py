# src/main_flow/stages/tickets.py
import json
import logging

from main_flow.stages.base import StageBase
from main_flow.state import Stage
from main_flow.config import Config

logger = logging.getLogger(__name__)


class TicketsStage(StageBase):
    """Stage 3: Decompose spec into task graph with blocking edges."""

    def __init__(self, state, config: Config):
        super().__init__(state, config)
        # Generate integration branch name based on spec slug
        self._slug = self._generate_slug()

    def _generate_slug(self) -> str:
        """Generate slug from spec for branch naming."""
        try:
            spec = (self.state.repo_root / "SPEC.md").read_text()  # noqa: F841 — dead read KEPT: njegov exception oblikuje error path ispod
            # Extract first few words from intent/goals for slug
            import re
            words = re.findall(r'\b\w+\b', self.state.spec_path.replace(".md", ""))
            return "-".join(words[:3]).lower() if words else "task"
        except Exception:
            return "task"

    def run(self) -> bool:
        try:
            spec = (self.state.repo_root / "SPEC.md").read_text()
        except FileNotFoundError:
            logger.error("SPEC.md not found")
            return False
        except (OSError, PermissionError) as e:
            logger.error("Failed to read SPEC.md: %s", e)
            return False

        # Generate tickets (simplified - real impl uses LLM)
        tickets = self._generate_tickets(spec)

        # Write ticket files
        tickets_dir = self.state.repo_root / "tickets"
        try:
            tickets_dir.mkdir(exist_ok=True)
            for i, (title, desc, deps) in enumerate(tickets, 1):
                ticket_id = f"TICKET-{i:03d}"
                content = f"""# {ticket_id}: {title}

## Description
{desc}

## Acceptance Criteria
- [ ] Criterion 1
- [ ] Criterion 2

## Dependencies
{', '.join(deps) if deps else 'None'}
"""
                (tickets_dir / f"{ticket_id}.md").write_text(content)
        except (OSError, PermissionError) as e:
            logger.error("Failed to write ticket files: %s", e)
            return False

        # Build task graph
        graph = self._build_graph(tickets)
        graph_path = self.state.repo_root / ".main-flow" / "task-graph.json"
        try:
            graph_path.parent.mkdir(exist_ok=True)
            graph_path.write_text(json.dumps(graph, indent=2))
        except (OSError, PermissionError) as e:
            logger.error("Failed to write task graph: %s", e)
            return False

        # Compute frontier (nodes with no unmet dependencies)
        try:
            self.state.frontier = self._compute_frontier(graph)
            self.state.task_graph_path = str(graph_path)
            # Set integration branch name for implement stage
            self.state.integration_branch = f"main-flow/integrate-{self._slug}"
            self.state.current_stage = Stage.IMPLEMENT
            self.state.save()
            return self.gate_passed()
        except (OSError, PermissionError) as e:
            logger.error("Failed to save state: %s", e)
            return False

    def _generate_tickets(self, spec: str) -> list[tuple[str, str, list[str]]]:
        # Simplified - real impl uses LLM to decompose spec
        return [
            ("Fix f_experiments schema declaration", "Add schema=FATHER_SCHEMA to f_experiments model __table_args__", []),
            ("Fix FK target qualification", "Ensure FK uses schema-qualified target father.f_experiments.id", ["TICKET-001"]),
            ("Create Alembic migration for f_experiments", "Create migration adding f_experiments to father schema", ["TICKET-001"]),
            ("Add test for create_all on fresh DB", "Create tests/postgres/test_father_create_all.py", ["TICKET-001", "TICKET-002", "TICKET-003"]),
        ]

    def _build_graph(self, tickets: list) -> dict:
        nodes = []
        edges = []
        for i, (title, desc, deps) in enumerate(tickets, 1):
            ticket_id = f"TICKET-{i:03d}"
            nodes.append({"id": ticket_id, "title": title, "status": "pending"})
            for dep in deps:
                edges.append({"from": dep, "to": ticket_id})
        return {"nodes": nodes, "edges": edges}

    def _compute_frontier(self, graph: dict) -> list[str]:
        all_nodes = {n["id"] for n in graph["nodes"]}
        has_incoming = {e["to"] for e in graph["edges"]}
        return sorted(all_nodes - has_incoming)

    def gate_passed(self) -> bool:
        graph_path = self.state.repo_root / ".main-flow" / "task-graph.json"
        if not graph_path.exists():
            return False
        graph = json.loads(graph_path.read_text())

        if not self._is_acyclic(graph):
            return False

        if not self.state.frontier:
            return False

        return True

    def _is_acyclic(self, graph: dict) -> bool:
        from collections import deque
        in_degree = {n["id"]: 0 for n in graph["nodes"]}
        adj = {n["id"]: [] for n in graph["nodes"]}
        for e in graph["edges"]:
            adj[e["from"]].append(e["to"])
            in_degree[e["to"]] += 1

        queue = deque([n for n, d in in_degree.items() if d == 0])
        count = 0
        while queue:
            n = queue.popleft()
            count += 1
            for m in adj[n]:
                in_degree[m] -= 1
                if in_degree[m] == 0:
                    queue.append(m)
        return count == len(graph["nodes"])
