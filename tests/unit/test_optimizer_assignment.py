from src.father.selfimprove.optimizer_assignment import optimizer_enabled


def test_optimizer_disabled_by_default(monkeypatch):
    monkeypatch.delenv("OPTIMIZER_ENABLED", raising=False)
    assert optimizer_enabled() is False

def test_optimizer_enabled_flag(monkeypatch):
    monkeypatch.setenv("OPTIMIZER_ENABLED", "true")
    assert optimizer_enabled() is True
