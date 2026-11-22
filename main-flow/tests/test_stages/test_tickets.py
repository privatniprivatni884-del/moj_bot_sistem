# tests/test_stages/test_tickets.py
import tempfile
import json
from pathlib import Path
from main_flow.stages.tickets import TicketsStage
from main_flow.state import State, Stage
from main_flow.config import Config


def test_tickets_creates_task_graph():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        state = State(repo)
        state.current_stage = Stage.TICKETS
        (repo / "SPEC.md").write_text("""# Spec
## Goals
- User can book appointments
## Data Model
| Term | Def |
| Appointment | Booking |
""")
        
        config = Config(
            tracker="local", language="python", test_cmd="pytest",
            lint_cmd="ruff", opencode_path="opencode"
        )
        stage = TicketsStage(state, config)
        
        result = stage.run()
        
        # Check tickets created
        tickets_dir = repo / "tickets"
        assert tickets_dir.exists()
        ticket_files = list(tickets_dir.glob("*.md"))
        assert len(ticket_files) >= 2
        
        # Check task graph
        graph_path = repo / ".main-flow" / "task-graph.json"
        assert graph_path.exists()
        graph = json.loads(graph_path.read_text())
        assert "nodes" in graph
        assert "edges" in graph
        assert len(graph["nodes"]) >= 2
        
        # Check frontier (no incoming edges)
        assert len(state.frontier) >= 1
        assert state.current_stage == Stage.IMPLEMENT


def test_tickets_gate_passes_for_valid_graph():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        state = State(repo)
        state.current_stage = Stage.TICKETS
        (repo / "SPEC.md").write_text("""# Spec
## Goals
- User can book appointments
## Data Model
| Term | Def |
| Appointment | Booking |
""")
        
        config = Config(
            tracker="local", language="python", test_cmd="pytest",
            lint_cmd="ruff", opencode_path="opencode"
        )
        stage = TicketsStage(state, config)
        
        stage.run()
        
        # Gate should pass for valid acyclic graph with frontier
        assert stage.gate_passed() is True


def test_tickets_gate_fails_for_cyclic_graph():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        state = State(repo)
        state.current_stage = Stage.TICKETS
        (repo / "SPEC.md").write_text("# Spec\n")
        
        config = Config(
            tracker="local", language="python", test_cmd="pytest",
            lint_cmd="ruff", opencode_path="opencode"
        )
        stage = TicketsStage(state, config)
        
        # Manually create a cyclic graph
        graph = {
            "nodes": [
                {"id": "TICKET-001", "title": "A", "status": "pending"},
                {"id": "TICKET-002", "title": "B", "status": "pending"},
            ],
            "edges": [
                {"from": "TICKET-001", "to": "TICKET-002"},
                {"from": "TICKET-002", "to": "TICKET-001"},
            ]
        }
        graph_path = repo / ".main-flow" / "task-graph.json"
        graph_path.parent.mkdir(parents=True, exist_ok=True)
        graph_path.write_text(json.dumps(graph, indent=2))
        state.task_graph_path = str(graph_path)
        state.frontier = ["TICKET-001"]
        state.save()
        
        # Gate should fail for cyclic graph
        assert stage.gate_passed() is False


def test_tickets_gate_fails_when_frontier_empty():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        state = State(repo)
        state.current_stage = Stage.TICKETS
        (repo / "SPEC.md").write_text("# Spec\n")
        
        config = Config(
            tracker="local", language="python", test_cmd="pytest",
            lint_cmd="ruff", opencode_path="opencode"
        )
        stage = TicketsStage(state, config)
        
        # Create graph where all nodes have incoming edges (cycle would cause this, 
        # but we can also test with empty graph)
        graph = {
            "nodes": [
                {"id": "TICKET-001", "title": "A", "status": "pending"},
            ],
            "edges": []
        }
        graph_path = repo / ".main-flow" / "task-graph.json"
        graph_path.parent.mkdir(parents=True, exist_ok=True)
        graph_path.write_text(json.dumps(graph, indent=2))
        state.task_graph_path = str(graph_path)
        state.frontier = []  # Empty frontier
        state.save()
        
        # Gate should fail when frontier is empty
        assert stage.gate_passed() is False


def test_tickets_task_graph_has_correct_structure():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        state = State(repo)
        state.current_stage = Stage.TICKETS
        (repo / "SPEC.md").write_text("""# Spec
## Goals
- User can book appointments
## Data Model
| Term | Def |
| Appointment | Booking |
""")
        
        config = Config(
            tracker="local", language="python", test_cmd="pytest",
            lint_cmd="ruff", opencode_path="opencode"
        )
        stage = TicketsStage(state, config)
        
        stage.run()
        
        graph_path = repo / ".main-flow" / "task-graph.json"
        graph = json.loads(graph_path.read_text())
        
        # Check node structure
        for node in graph["nodes"]:
            assert "id" in node
            assert "title" in node
            assert "status" in node
            assert node["status"] == "pending"
        
        # Check edge structure
        for edge in graph["edges"]:
            assert "from" in edge
            assert "to" in edge
        
        # Check all edges reference valid nodes
        node_ids = {n["id"] for n in graph["nodes"]}
        for edge in graph["edges"]:
            assert edge["from"] in node_ids
            assert edge["to"] in node_ids


def test_tickets_frontier_computed_correctly():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        state = State(repo)
        state.current_stage = Stage.TICKETS
        (repo / "SPEC.md").write_text("""# Spec
## Goals
- User can book appointments
## Data Model
| Term | Def |
| Appointment | Booking |
""")
        
        config = Config(
            tracker="local", language="python", test_cmd="pytest",
            lint_cmd="ruff", opencode_path="opencode"
        )
        stage = TicketsStage(state, config)
        
        stage.run()
        
        graph_path = repo / ".main-flow" / "task-graph.json"
        graph = json.loads(graph_path.read_text())
        
        # Compute expected frontier manually
        all_nodes = {n["id"] for n in graph["nodes"]}
        has_incoming = {e["to"] for e in graph["edges"]}
        expected_frontier = sorted(all_nodes - has_incoming)
        
        assert state.frontier == expected_frontier
        assert len(state.frontier) >= 1


def test_tickets_ticket_files_have_required_sections():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        (repo / ".git").mkdir()
        state = State(repo)
        state.current_stage = Stage.TICKETS
        (repo / "SPEC.md").write_text("""# Spec
## Goals
- User can book appointments
## Data Model
| Term | Def |
| Appointment | Booking |
""")
        
        config = Config(
            tracker="local", language="python", test_cmd="pytest",
            lint_cmd="ruff", opencode_path="opencode"
        )
        stage = TicketsStage(state, config)
        
        stage.run()
        
        tickets_dir = repo / "tickets"
        ticket_files = list(tickets_dir.glob("*.md"))
        
        for ticket_file in ticket_files:
            content = ticket_file.read_text()
            assert "# TICKET-" in content
            assert "## Description" in content
            assert "## Acceptance Criteria" in content
            assert "## Dependencies" in content
            # Check for checkbox items in acceptance criteria
            assert "- [ ]" in content