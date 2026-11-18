# tests/unit/test_botops_config.py
from src.father.botops.config import (
    get_model_router_config,
    get_provider_config,
    load_botops_config,
)


def test_load_botops_config():
    config = load_botops_config()
    assert isinstance(config, dict)
    assert "model_router" in config
    assert config["model_router"]["enable_local_fallback"] is False
    assert len(config["model_router"]["model_chain"]) == 6
    assert config["model_router"]["groq"]["models"][0]["name"] == "llama-3.1-8b-instant"


def test_get_model_router_config():
    config = load_botops_config()
    mr_config = get_model_router_config(config)
    assert isinstance(mr_config, dict)
    assert "model_chain" in mr_config
    assert "enable_local_fallback" in mr_config


def test_get_provider_config():
    config = load_botops_config()
    groq_config = get_provider_config(config, "groq")
    assert isinstance(groq_config, dict)
    assert "api_key_env" in groq_config
    assert "models" in groq_config
    assert groq_config["api_key_env"] == "GROQ_API_KEY"
