"""Power Analysis Agent facade (SI-5 v2-2 Phase 2 Task 5).

Re-exports the public surface from the zone modules:
- power_agent_core: Alert + run_power_monitor_once
- power_agent_design: suggest_experiment_design
- power_agent_interpret: interpret_experiment_result
"""

from __future__ import annotations

from src.father.selfimprove.power_agent_core import Alert as Alert
from src.father.selfimprove.power_agent_core import (
    run_power_monitor_once as run_power_monitor_once,
)
from src.father.selfimprove.power_agent_design import (
    suggest_experiment_design as suggest_experiment_design,
)
from src.father.selfimprove.power_agent_interpret import (
    interpret_experiment_result as interpret_experiment_result,
)

__all__ = [
    "Alert",
    "run_power_monitor_once",
    "suggest_experiment_design",
    "interpret_experiment_result",
]
