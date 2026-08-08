from src.commands.registry import registry


def test_owner_commands_marked_in_registry():
    owner_ids = {s.id for s in registry.for_bot("child") if s.owner_only}
    assert "add_service" in owner_ids
    assert "block" in owner_ids
    assert "import" in owner_ids


def test_client_commands_not_owner():
    owner_ids = {s.id for s in registry.for_bot("child") if s.owner_only}
    for cmd in (
        "client",
        "my_clients",
        "mark_arrival",
        "client_search",
        "unmet_requests",
        "profile",
        "profile_completeness",
        "daily_report",
    ):
        assert cmd in owner_ids, f"{cmd} mora biti owner_only"
    assert not registry.get("help").owner_only
