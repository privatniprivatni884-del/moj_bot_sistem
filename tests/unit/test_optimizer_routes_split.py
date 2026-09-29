"""Structural contract for the optimizer route split (house-rules 400-line limit).

`src/father/routes/optimizer.py` exceeded the 400-line house rule, so the
golden-set handlers and the model-catalog handlers moved into their own
modules. `routes/__init__.py` reaches handlers as attributes of the
`optimizer` module, so that module must keep re-exporting all of them.
"""
from __future__ import annotations

import pytest

GOLDEN_SET_HANDLERS = [
    "golden_sets_list_handler",
    "golden_sets_create_handler",
    "golden_set_versions_handler",
    "golden_set_version_handler",
    "golden_set_update_handler",
    "golden_set_deprecate_handler",
]

MODEL_CATALOG_HANDLERS = [
    "optimizer_models_list_handler",
    "optimizer_models_sync_handler",
]

CORE_HANDLERS = [
    "optimizer_status_handler",
    "optimizer_override_handler",
    "optimizer_proposals_handler",
    "optimizer_proposals_approve_handler",
    "optimizer_proposals_reject_handler",
    "optimizer_rollback_handler",
    "optimizer_rollback_history_handler",
    "optimizer_metrics_handler",
    "optimizer_roi_handler",
    "optimizer_evaluate_handler",
    "optimizer_evaluate_batch_handler",
    "optimizer_force_approve_handler",
    "optimizer_force_approve_rollback_handler",
]

ALL_HANDLERS = CORE_HANDLERS + GOLDEN_SET_HANDLERS + MODEL_CATALOG_HANDLERS


@pytest.mark.parametrize("name", GOLDEN_SET_HANDLERS)
def test_golden_sets_module_exports_handler(name: str) -> None:
    from src.father.routes import golden_sets

    assert callable(getattr(golden_sets, name))


@pytest.mark.parametrize("name", MODEL_CATALOG_HANDLERS)
def test_models_module_exports_handler(name: str) -> None:
    from src.father.routes import models

    assert callable(getattr(models, name))


@pytest.mark.parametrize("name", ALL_HANDLERS)
def test_optimizer_module_reexports_every_handler(name: str) -> None:
    from src.father.routes import optimizer

    assert callable(getattr(optimizer, name))


def test_optimizer_all_covers_every_handler() -> None:
    from src.father.routes import optimizer

    assert set(optimizer.__all__) == set(ALL_HANDLERS)


@pytest.mark.parametrize(
    "module_name", ["golden_sets", "models", "optimizer", "__init__"]
)
def test_split_modules_stay_under_400_lines(module_name: str) -> None:
    import pathlib

    import src.father.routes as routes_pkg

    path = pathlib.Path(routes_pkg.__file__).parent / f"{module_name}.py"
    line_count = len(path.read_text().splitlines())
    assert line_count <= 400, f"{path.name} has {line_count} lines"
