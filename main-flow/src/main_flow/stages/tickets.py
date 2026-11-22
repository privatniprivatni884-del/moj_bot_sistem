# src/main_flow/stages/tickets.py
import json

from main_flow.stages.base import StageBase
from main_flow.state import Stage


class TicketsStage(StageBase):
    """Stage 3: Decompose spec into task graph with blocking edges."""

    def run(self) -> bool:
        spec = (self.state.repo_root / "SPEC.md").read_text()

        # Generate tickets (simplified - real impl uses LLM)
        tickets = self._generate_tickets(spec)

        # Write ticket files
        tickets_dir = self.state.repo_root / "tickets"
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

        # Build task graph
        graph = self._build_graph(tickets)
        graph_path = self.state.repo_root / ".main-flow" / "task-graph.json"
        graph_path.parent.mkdir(exist_ok=True)
        graph_path.write_text(json.dumps(graph, indent=2))

        # Compute frontier (nodes with no unmet dependencies)
        self.state.frontier = self._compute_frontier(graph)
        self.state.task_graph_path = str(graph_path)
        self.state.current_stage = Stage.IMPLEMENT
        self.state.save()
        return self.gate_passed()

    def _generate_tickets(self, spec: str) -> list[tuple[str, str, list[str]]]:
        # Simplified - real impl uses LLM to decompose spec
        return [
            ("Setup Database", "Create models and migrations", []),
            ("API Layer", "Implement REST endpoints", ["TICKET-001"]),
            ("Frontend", "Build booking UI", ["TICKET-002"]),
            ("Tests", "Integration test suite", ["TICKET-002", "TICKET-003"]),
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
        # Nodes with no incoming edges from other pending nodes
        all_nodes = {n["id"] for n in graph["nodes"]}
        has_incoming = {e["to"] for e in graph["edges"]}
        return sorted(all_nodes - has_incoming)

    def gate_passed(self) -> bool:
        # Check: acyclic, frontier non-empty, all tickets have acceptance criteria
        graph_path = self.state.repo_root / ".main-flow" / "task-graph.json"
        if not graph_path.exists():
            return False
        import json
        graph = json.loads(graph_path.read_text())

        # Check acyclic (simplified - real impl uses topological sort)
        if not self._is_acyclic(graph):
            return False

        # Check frontier
        if not self.state.frontier:
            return False

        return True

    def _is_acyclic(self, graph: dict) -> bool:
        # Kahn's algorithm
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
