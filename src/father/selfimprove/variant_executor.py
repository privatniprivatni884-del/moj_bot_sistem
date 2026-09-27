"""Executors for A/B experiment variants.

Three execution paths share a single dispatch entrypoint:

- ``prompt`` variants replace the system prompt fed to the LLM.
- ``workflow`` variants call an alternate implementation referenced by a
  dotted import path in ``config["workflow"]``.
- ``model`` variants swap the model/parameters used for the LLM call.
"""

from __future__ import annotations

import importlib
import inspect
from typing import Any, Callable

from src.father.groq_client import DEFAULT_GROQ_MODEL, chat_completion

__all__ = [
    "execute_model_variant",
    "execute_prompt_variant",
    "execute_variant",
    "execute_workflow_variant",
]


async def execute_prompt_variant(
    config: dict[str, Any],
    context: str,
    *,
    route: dict | None = None,
    db_cfg: Any | None = None,
) -> str:
    """Run a prompt variant.

    Uses ``config["prompt"]`` as the system prompt and sends ``context`` as
    the user message to the default LLM endpoint.

    Args:
        config: Variant configuration with "prompt" key
        context: User message context
        route: Optional route descriptor from model registry (keyword-only)
        db_cfg: Optional DB config (keyword-only)

    Returns:
        Model response text
    """
    if "prompt" not in config:
        raise ValueError("Prompt variant config must include 'prompt'")
    return await chat_completion(
        config["prompt"], context, route=route, db_cfg=db_cfg
    )


async def execute_workflow_variant(
    config: dict[str, Any],
    input_data: Any,
    *,
    route: dict | None = None,
    db_cfg: Any | None = None,
) -> Any:
    """Run a workflow variant.

    Imports the callable named by ``config["workflow"]`` (dotted path) and
    invokes it with ``input_data`` as its single argument. Sync and async
    callables are both supported.

    Args:
        config: Variant configuration with "workflow" key
        input_data: Input data for the workflow
        route: Optional route descriptor from model registry (keyword-only)
        db_cfg: Optional DB config (keyword-only)

    Returns:
        Workflow result
    """
    workflow = config.get("workflow")
    if not workflow:
        raise ValueError("Workflow variant config must include 'workflow'")
    fn = _import_callable(workflow)
    result = fn(input_data)
    if inspect.isawaitable(result):
        result = await result
    return result


async def execute_model_variant(
    config: dict[str, Any],
    messages: Any,
    *,
    route: dict | None = None,
    db_cfg: Any | None = None,
) -> str:
    """Run a model variant.

    ``messages`` must be a ``(system_prompt, user_message)`` pair. The LLM
    call goes to ``config["model"]`` (defaulting to the global default model)
    with ``config["temperature"]`` (defaulting to ``0.1``).

    Args:
        config: Variant configuration with optional "model" and "temperature"
        messages: (system_prompt, user_message) pair
        route: Optional route descriptor from model registry (keyword-only)
        db_cfg: Optional DB config (keyword-only)

    Returns:
        Model response text
    """
    if not isinstance(messages, (tuple, list)) or len(messages) != 2:
        raise ValueError("messages must be a (system_prompt, user_message) pair")
    system_prompt, user_message = messages
    model = config.get("model", DEFAULT_GROQ_MODEL)
    temperature = config.get("temperature", 0.1)
    return await chat_completion(
        system_prompt, user_message, model=model, temperature=temperature,
        route=route, db_cfg=db_cfg
    )


async def execute_variant(
    variant_type: str,
    config: dict[str, Any],
    *,
    route: dict | None = None,
    db_cfg: Any | None = None,
    **payload: Any,
) -> Any:
    """Dispatch to the executor matching ``variant_type``.

    Payload keys per variant type:
    - ``prompt``: ``context``
    - ``workflow``: ``input_data``
    - ``model``: ``messages`` (a ``(system_prompt, user_message)`` pair)

    Args:
        variant_type: One of "prompt", "workflow", "model"
        config: Variant configuration
        route: Optional route descriptor from model registry (keyword-only)
        db_cfg: Optional DB config (keyword-only)
        **payload: Variant-specific payload

    Returns:
        Execution result
    """
    if variant_type == "prompt":
        return await execute_prompt_variant(config, payload.get("context", ""), route=route, db_cfg=db_cfg)
    if variant_type == "workflow":
        return await execute_workflow_variant(config, payload.get("input_data"), route=route, db_cfg=db_cfg)
    if variant_type == "model":
        return await execute_model_variant(config, payload.get("messages"), route=route, db_cfg=db_cfg)
    raise ValueError(f"Unsupported variant_type: {variant_type!r}")


def _import_callable(dotted_path: str) -> Callable[..., Any]:
    """Resolve a dotted ``module.attr`` path to a callable."""
    module_name, _, attr = dotted_path.rpartition(".")
    if not module_name or not attr:
        raise ValueError(f"Invalid workflow path: {dotted_path!r}")
    try:
        module = importlib.import_module(module_name)
    except ImportError as exc:
        raise ValueError(f"Could not import workflow module {module_name!r}") from exc
    try:
        fn = getattr(module, attr)
    except AttributeError as exc:
        raise ValueError(f"Workflow {attr!r} not found in {module_name!r}") from exc
    if not callable(fn):
        raise ValueError(f"Workflow path {dotted_path!r} is not callable")
    return fn
