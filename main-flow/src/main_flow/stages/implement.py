# src/main_flow/stages/implement.py
"""Stage 4: Run implementer subagents on frontier tickets in parallel."""

import json
import logging
import time
from pathlib import Path

from main_flow.orchestrator.merger import Merger
from main_flow.orchestrator.subagent import SubagentSpawner
from main_flow.orchestrator.worktree import WorktreeManager
from main_flow.stages.base import StageBase

logger = logging.getLogger(__name__)


class ImplementStage(StageBase):
    """Stage 4: Run implementer subagents on frontier tickets in parallel."""

    def run(self) -> bool:
        try:
            # Create integration branch
            merger = Merger(
                self.state.repo_root,
                self.state.integration_branch,
                getattr(self.config, "merge_strategy", "no-ff"),
                getattr(self.config, "base_branch", "main"),
            )
            merger.create_integration_branch()

            worktree_mgr = WorktreeManager(self.state.repo_root)
            subagent_spawner = SubagentSpawner(self.state.repo_root, self.config.opencode_path)

            # Load task graph
            graph_path = Path(self.state.task_graph_path)
            try:
                graph = json.loads(graph_path.read_text())
            except FileNotFoundError:
                logger.error("Task graph not found at %s", graph_path)
                return False
            except json.JSONDecodeError as e:
                logger.error("Invalid JSON in task graph at %s: %s", graph_path, e)
                return False

            node_map = {n["id"]: n for n in graph["nodes"]}

            # Build adjacency for dependency tracking
            children = {n["id"]: [] for n in graph["nodes"]}
            for e in graph["edges"]:
                children[e["from"]].append(e["to"])

            running = {}  # ticket_id -> (proc, worktree_path, commit_sha)
            max_parallel = self.config.parallel_subagents
            poll_interval = getattr(self.config, "poll_interval_seconds", 2)

            while self.state.frontier or running:
                # Start new subagents up to parallel limit
                while len(running) < max_parallel and self.state.frontier:
                    ticket_id = self.state.frontier.pop(0)
                    self._start_subagent(ticket_id, worktree_mgr, subagent_spawner, running, node_map)

                # Check for completions
                completed = []
                for ticket_id, (proc, wt_path, _) in list(running.items()):
                    completion = subagent_spawner.check_completion(ticket_id)
                    if completion:
                        completed.append((ticket_id, completion, wt_path))
                        del running[ticket_id]

                # Process completions
                for ticket_id, completion, wt_path in completed:
                    self._handle_completion(ticket_id, completion, wt_path, merger, graph, node_map, children)

                if running:
                    time.sleep(poll_interval)  # Poll interval from config

            # Final code review on integration branch
            self._final_review()

            return self.gate_passed()
        except (OSError, PermissionError) as e:
            logger.error("Implement stage failed due to I/O error: %s", e)
            return False
        except Exception as e:
            logger.exception("Implement stage failed unexpectedly: %s", e)
            return False

    def _start_subagent(self, ticket_id, worktree_mgr, spawner, running, node_map):
        wt_path = worktree_mgr.create(f"ticket-{ticket_id.lower()}", self.state.integration_branch)

        # Resolve all paths as absolute paths relative to repo_root
        repo_root = Path(self.state.repo_root).resolve()
        spec_path = (repo_root / getattr(self.state, "spec_path", "SPEC.md")).resolve()
        tickets_dir = (repo_root / getattr(self.state, "tickets_dir", "tickets")).resolve()
        glossary_path = (repo_root / getattr(self.state, "glossary_path", "GLOSSARY.md")).resolve()

        # Verify paths exist
        for p in [spec_path, tickets_dir, glossary_path]:
            if not p.exists():
                logger.warning("Path does not exist: %s", p)

        proc = spawner.spawn(
            ticket_id=ticket_id,
            worktree_path=wt_path,
            spec_path=spec_path,
            ticket_path=(tickets_dir / f"{ticket_id}.md").resolve(),
            glossary_path=glossary_path,
        )

        # Update node status in graph
        node_map[ticket_id]["status"] = "running"
        self._save_graph(node_map)

        running[ticket_id] = (proc, wt_path, None)

    def _handle_completion(self, ticket_id, completion, wt_path, merger, graph, node_map, children):
        if completion["tests_passed"] and completion["review_verdict"] == "clean":
            # Merge
            success = merger.merge_ticket(ticket_id, wt_path, completion["commit_sha"])
            if success:
                self.state.completed_tickets.append(ticket_id)
                node_map[ticket_id]["status"] = "done"

                # Unlock dependent tickets
                for child_id in children.get(ticket_id, []):
                    # Check if all dependencies met
                    deps_met = all(
                        dep in self.state.completed_tickets
                        for dep in self._get_dependencies(child_id, graph)
                    )
                    if deps_met and child_id not in self.state.completed_tickets and child_id not in self.state.frontier:
                        self.state.frontier.append(child_id)
                        node_map[child_id]["status"] = "ready"
            else:
                node_map[ticket_id]["status"] = "conflict"
        else:
            node_map[ticket_id]["status"] = "failed"

        self._save_graph(node_map)
        self.state.save()

    def _get_dependencies(self, ticket_id, graph):
        return [e["from"] for e in graph["edges"] if e["to"] == ticket_id]

    def _save_graph(self, node_map):
        graph_path = Path(self.state.task_graph_path)
        try:
            graph = json.loads(graph_path.read_text())
        except (FileNotFoundError, json.JSONDecodeError) as e:
            logger.error("Failed to read task graph for saving: %s", e)
            return
        graph["nodes"] = list(node_map.values())
        graph_path.write_text(json.dumps(graph, indent=2))

    def _final_review(self):
        # Spawn final code-review subagent on integration branch
        pass

    def gate_passed(self) -> bool:
        return len(self.state.completed_tickets) > 0 and len(self.state.frontier) == 0
