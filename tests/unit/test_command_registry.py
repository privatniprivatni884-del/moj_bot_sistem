from src.commands.registry import registry
from src.commands.spec_data import COMMANDS


def test_unique_ids():
    ids = [(s.id, s.bot) for s in COMMANDS]
    assert len(ids) == len(set(ids))


def test_all_commands_have_sr_and_en():
    for s in COMMANDS:
        assert "sr" in s.names and "en" in s.names, s.id


def test_lookup_by_name_and_language():
    spec = registry.lookup("dodaj_uslugu")
    assert spec is not None and spec.id == "add_service"
    assert registry.lookup("add_service").id == "add_service"


def test_lookup_by_legacy_alias():
    assert registry.lookup("dodaj_usluga").id == "add_service"


def test_lookup_unknown_returns_none():
    assert registry.lookup("ne_postojim") is None


def test_names_includes_all_forms():
    names = registry.names("help")
    assert {"pomoc", "help"} <= set(names)


def test_help_text_filters_owner_and_hidden():
    client_help = registry.help_text("sr", is_owner=False)
    owner_help = registry.help_text("sr", is_owner=True)
    assert "/dodaj_uslugu" in owner_help
    assert "/dodaj_uslugu" not in client_help
    assert "otkazi" in client_help or "pomoc" in client_help


def test_menu_built_per_role():
    menu = registry.build_menu("sr", "client")
    assert isinstance(menu, list)


def test_conversation_flag_only_on_conv_commands():
    by_id_bot = {(s.id, s.bot): s for s in COMMANDS}
    assert by_id_bot[("toggle_father", "godfather")].conversation is True
    assert by_id_bot[("propagate", "godfather")].conversation is True
    assert by_id_bot[("cancel", "godfather")].conversation is True
    assert by_id_bot[("cancel", "child")].conversation is False
    assert by_id_bot[("start", "godfather")].conversation is False


def test_conversation_spec_names_still_resolve():
    assert "promeni_rezim" in registry.names("toggle_father")
    assert "propagiraj" in registry.names("propagate")
    assert "otkazi" in registry.names("cancel")
