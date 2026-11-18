# src/father/botops/cli.py
from __future__ import annotations

import asyncio
import os
import sys

from src.father.botops.config import load_botops_config
from src.father.botops.model_router import ModelEndpoint, ModelRouter, ModelTier


async def demo():
    """Demo ModelRouter functionality."""
    # Load config
    config = load_botops_config()
    model_router_config = config.get("model_router", {})

    # Build model chain from config
    model_chain = []

    # Build ModelEndpoints from provider configs
    groq_config = model_router_config.get("groq", {})
    groq_models = groq_config.get("models", [])
    for m in groq_models:
        if not m.get("free", False):
            continue
        model_chain.append(ModelEndpoint(
            name=f"groq-{m['name']}",
            tier=ModelTier.FREE_FAST,
            provider="groq",
            model_id=m["name"],
            api_base="https://api.groq.com/openai/v1",
            api_key_env=groq_config.get("api_key_env", "GROQ_API_KEY"),
            daily_limit=m.get("daily_limit", 14400),
            rpm_limit=m.get("rpm", 30),
            priority=m.get("priority", 1),
            free=m.get("free", False),
        ))

    openrouter_config = model_router_config.get("openrouter", {})
    openrouter_models = openrouter_config.get("models", [])
    for m in openrouter_models:
        model_chain.append(ModelEndpoint(
            name=f"openrouter-{m['name']}",
            tier=ModelTier.FREE_FAST if m.get("free") else ModelTier.CHEAP_PAID,
            provider="openrouter",
            model_id=m["name"],
            api_base="https://openrouter.ai/api/v1",
            api_key_env=openrouter_config.get("api_key_env", "OPENROUTER_API_KEY"),
            daily_limit=m.get("daily_limit", 1000),
            rpm_limit=m.get("rpm", 20),
            priority=m.get("priority", 1),
            free=m.get("free", False),
        ))

    together_config = model_router_config.get("together", {})
    together_models = together_config.get("models", [])
    for m in together_models:
        model_chain.append(ModelEndpoint(
            name=f"together-{m['name']}",
            tier=ModelTier.FREE_FAST if m.get("free") else ModelTier.CHEAP_PAID,
            provider="together",
            model_id=m["name"],
            api_base="https://api.together.xyz/v1",
            api_key_env=together_config.get("api_key_env", "TOGETHER_API_KEY"),
            daily_limit=m.get("daily_limit", 1000),
            rpm_limit=m.get("rpm", 20),
            priority=m.get("priority", 1),
            free=m.get("free", False),
        ))

    ollama_config = model_router_config.get("ollama", {})
    if ollama_config.get("enabled") and model_router_config.get("enable_local_fallback"):
        ollama_models = ollama_config.get("models", [])
        for m in ollama_models:
            model_chain.append(ModelEndpoint(
                name=f"ollama-{m['name']}",
                tier=ModelTier.FREE_LOCAL,
                provider="ollama",
                model_id=m["name"],
                api_base=ollama_config.get("api_base", "http://localhost:11434/v1"),
                api_key_env="",
                daily_limit=m.get("daily_limit", 999999),
                rpm_limit=m.get("rpm", 60),
                priority=m.get("priority", 1),
                free=True,
            ))

    print(f"Loaded {len(model_chain)} models:")
    for m in model_chain:
        print(f"  - {m.name} ({m.provider}) tier={m.tier.name} free={m.free}")

    router = ModelRouter(model_chain=model_chain, db_cfg=None, config=model_router_config)

    # Test basic routing
    model = router.get_available_model()
    print(f"\nSelected model: {model.name} ({model.provider})")

    # Test chat completion if API key is available
    api_key_env = model.api_key_env
    if api_key_env and os.environ.get(api_key_env):
        print("Testing chat completion...")
        try:
            content, usage = await router.chat_completion(
                system_prompt="Test", user_message="Hello, respond with 'OK'",
                agent_role="cli_demo"
            )
            print(f"Response: {content[:100]}...")
            print(f"Usage: {usage}")
        except Exception as e:
            print(f"Chat completion error: {e}")
    else:
        print(f"\nSkipping chat completion (no {api_key_env} env var)")


def main():
    """Entry point for python -m src.father.botops.model_router"""
    try:
        asyncio.run(demo())
    except KeyboardInterrupt:
        print("\nInterrupted")
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    import os
    main()
