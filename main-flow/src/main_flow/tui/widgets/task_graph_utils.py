# src/main_flow/tui/widgets/task_graph_utils.py
"""Shared utilities for building task graph trees from JSON data."""

# ruff: noqa: I001 (keep Path before json per issue requirement)
from pathlib import Path
import json

STATUS_ICONS = {
    "pending": "○",
    "ready": "▸",
    "running": "◉",
    "done": "✓",
}


def load_task_graph(graph_path: Path) -> dict | None:
    """Load task graph from JSON file. Returns None if file doesn't exist or is invalid."""
    if not graph_path.exists():
        return None
    try:
        return json.loads(graph_path.read_text())
    except (json.JSONDecodeError, OSError):
        return None


def build_node_map_and_children(graph: dict) -> tuple[dict, dict, list]:
    """
    Build node map, children adjacency list, and root nodes from graph.

    Returns:
        tuple of (node_map, children, roots)
    """
    node_map = {n["id"]: n for n in graph["nodes"]}
    children = {n["id"]: [] for n in graph["nodes"]}
    for e in graph["edges"]:
        children[e["from"]].append(e["to"])

    # Find roots (no incoming edges)
    has_parent = {e["to"] for e in graph["edges"]}
    roots = [n["id"] for n in graph["nodes"] if n["id"] not in has_parent]

    return node_map, children, roots


def add_node_to_tree(parent, node_id: str, node_map: dict, children: dict, graph: dict):
    """Recursively add a node and its children to a Textual Tree widget."""
    node = node_map[node_id]
    status_icon = STATUS_ICONS.get(node.get("status", "pending"), "?")
    label = f"{status_icon} {node_id}: {node['title']}"
    tree_node = parent.add(label)
    tree_node.data = node_id

    for child_id in children.get(node_id, []):
        add_node_to_tree(tree_node, child_id, node_map, children, graph)


def populate_tree_from_graph(tree, graph: dict):
    """Clear and populate a Textual Tree widget from a task graph dict."""
    tree.clear()
    node_map, children, roots = build_node_map_and_children(graph)
    for root_id in roots:
        add_node_to_tree(tree.root, root_id, node_map, children, graph)
    tree.root.expand_all()
