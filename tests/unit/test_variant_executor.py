from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from src.father.groq_client import DEFAULT_GROQ_MODEL
from src.father.selfimprove.variant_executor import (
    execute_model_variant,
    execute_prompt_variant,
    execute_variant,
    execute_workflow_variant,
)


def sample_workflow(input_data: dict) -> dict:
    """Synchronous workflow used as a target for execute_workflow_variant."""
    return {"workflow_result": input_data.get("question", "").upper()}


async def async_sample_workflow(input_data: dict) -> dict:
    """Asynchronous workflow used as a target for execute_workflow_variant."""
    return {"workflow_result": f"async:{input_data.get('question', '')}"}


@pytest.mark.asyncio
async def test_prompt_variant_uses_config_prompt_as_system_prompt():
    config = {"prompt": "Ti si bot za pravne savete."}
    context = "Kako da podnesem prijavu?"

    with patch(
        "src.father.selfimprove.variant_executor.chat_completion",
        new=AsyncMock(return_value="Procitaj uputstvo na portalu."),
    ) as mock_chat:
        result = await execute_prompt_variant(config, context)

    assert result == "Procitaj uputstvo na portalu."
    mock_chat.assert_awaited_once_with(config["prompt"], context)


@pytest.mark.asyncio
async def test_prompt_variant_raises_when_prompt_missing():
    with pytest.raises(ValueError, match="prompt"):
        await execute_prompt_variant({"temperature": 0.5}, "context")


@pytest.mark.asyncio
async def test_workflow_variant_calls_sync_workflow():
    config = {"workflow": "tests.unit.test_variant_executor.sample_workflow"}
    input_data = {"question": "sta ako nisam zadovoljan"}

    result = await execute_workflow_variant(config, input_data)

    assert result == {"workflow_result": "STA AKO NISAM ZADOVOLJAN"}


@pytest.mark.asyncio
async def test_workflow_variant_awaits_async_workflow():
    config = {"workflow": "tests.unit.test_variant_executor.async_sample_workflow"}
    input_data = {"question": "odbijena zalba"}

    result = await execute_workflow_variant(config, input_data)

    assert result == {"workflow_result": "async:odbijena zalba"}


@pytest.mark.asyncio
async def test_workflow_variant_raises_when_workflow_missing():
    with pytest.raises(ValueError, match="workflow"):
        await execute_workflow_variant({}, {"question": "x"})


@pytest.mark.asyncio
async def test_workflow_variant_raises_when_path_invalid():
    with pytest.raises(ValueError, match="missing_module"):
        await execute_workflow_variant({"workflow": "tests.unit.missing_module.do_thing"}, {})


@pytest.mark.asyncio
async def test_model_variant_forwards_model_and_temperature():
    config = {"model": "openai/gpt-4o-mini", "temperature": 0.9}
    messages = ("Sistem za procenu rizika", "Klijent je ljut zbog odbijanja.")

    with patch(
        "src.father.selfimprove.variant_executor.chat_completion",
        new=AsyncMock(return_value="Predlozi kompromis."),
    ) as mock_chat:
        result = await execute_model_variant(config, messages)

    assert result == "Predlozi kompromis."
    mock_chat.assert_awaited_once_with(
        messages[0],
        messages[1],
        model="openai/gpt-4o-mini",
        temperature=0.9,
    )


@pytest.mark.asyncio
async def test_model_variant_uses_defaults_when_config_omits_params():
    config = {}
    messages = ("Sistem", "Poruka")

    with patch(
        "src.father.selfimprove.variant_executor.chat_completion",
        new=AsyncMock(return_value="odgovor"),
    ) as mock_chat:
        result = await execute_model_variant(config, messages)

    assert result == "odgovor"
    mock_chat.assert_awaited_once_with(
        "Sistem", "Poruka", model=DEFAULT_GROQ_MODEL, temperature=0.1
    )


@pytest.mark.asyncio
async def test_model_variant_rejects_invalid_messages():
    with pytest.raises(ValueError, match="messages"):
        await execute_model_variant({"model": "m"}, "samo string")
    with pytest.raises(ValueError, match="messages"):
        await execute_model_variant({"model": "m"}, ("samo",))


@pytest.mark.asyncio
async def test_execute_variant_dispatches_by_type():
    prompt_config = {"prompt": "P", "context": "C"}
    with patch(
        "src.father.selfimprove.variant_executor.chat_completion",
        new=AsyncMock(return_value="ok"),
    ) as mock_chat:
        result = await execute_variant("prompt", prompt_config, context="C")
    assert result == "ok"
    mock_chat.assert_awaited_once_with("P", "C")

    workflow_result = await execute_variant(
        "workflow",
        {"workflow": "tests.unit.test_variant_executor.sample_workflow"},
        input_data={"question": "zalba"},
    )
    assert workflow_result == {"workflow_result": "ZALBA"}

    with patch(
        "src.father.selfimprove.variant_executor.chat_completion",
        new=AsyncMock(return_value="model odgovor"),
    ):
        model_result = await execute_variant("model", {"model": "m"}, messages=("s", "u"))
    assert model_result == "model odgovor"


@pytest.mark.asyncio
async def test_execute_variant_raises_for_unknown_type():
    with pytest.raises(ValueError, match="unsupported|Unsupported"):
        await execute_variant("guardrail", {})
