from __future__ import annotations

from src.father.selfimprove.experiment import (
    conclude_experiment,
    create_experiment,
    get_experiment,
    pause_experiment,
    resume_experiment,
    start_experiment,
)


async def create_experiment_web(db_cfg, data: dict, created_by: str):
    """Create experiment via web API with audit trail."""
    data = dict(data)  # Copy to avoid mutating caller's dict
    data["created_by"] = created_by
    return await create_experiment(db_cfg, data)


async def start_experiment_web(db_cfg, exp_id: int, started_by: str):
    """Start experiment via web API with audit trail."""
    await start_experiment(db_cfg, exp_id, actor=started_by)
    return await get_experiment(db_cfg, exp_id)


async def pause_experiment_web(db_cfg, exp_id: int, paused_by: str):
    """Pause experiment via web API with audit trail."""
    await pause_experiment(db_cfg, exp_id, actor=paused_by)
    return await get_experiment(db_cfg, exp_id)


async def resume_experiment_web(db_cfg, exp_id: int, resumed_by: str):
    """Resume experiment via web API with audit trail."""
    await resume_experiment(db_cfg, exp_id, actor=resumed_by)
    return await get_experiment(db_cfg, exp_id)


async def conclude_experiment_web(db_cfg, exp_id: int, winner_variant_id: int, concluded_by: str):
    """Conclude experiment via web API with audit trail."""
    await conclude_experiment(db_cfg, exp_id, winner_variant_id, actor=concluded_by)
    return await get_experiment(db_cfg, exp_id)
