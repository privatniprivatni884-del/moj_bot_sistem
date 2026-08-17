from src.bot.child.ui_labels import BUTTON_LABELS

# (menu_key, button_key) parovi koji predstavljaju isti pojam
MENU_BUTTON_PAIRS = {
    "termini": "appointments",
    "usluge": "services",
    "izvestaji": "reports",
    "podesavanja": "settings",
    "my_schedule": "my_schedule",
    "my_appts": "my_appointments",
    "my_services": "my_services",
    "book": "book",
    "cancel_apt": "cancel",
}


def test_menu_labels_match_button_labels_for_shared_concepts():
    from src.commands.spec_data import MENU_LABELS

    for menu_key, button_key in MENU_BUTTON_PAIRS.items():
        for lang in ("sr", "en"):
            assert MENU_LABELS[lang][menu_key] == BUTTON_LABELS[button_key][lang], (
                f"{menu_key}/{button_key}/{lang}"
            )


def test_all_labels_have_sr_and_en_with_emoji():
    for key, labels in BUTTON_LABELS.items():
        assert "sr" in labels, key
        assert "en" in labels, key
        assert labels["sr"].strip() != "", key
        assert labels["en"].strip() != "", key
        # prvi karakter mora biti emoji (non-ascii) ili razmak posle emoji
        assert any(ord(c) > 0x1F00 for c in labels["sr"]), key


def test_action_labels_use_correct_emoji():
    assert BUTTON_LABELS["confirm"]["sr"].startswith("✅")
    assert BUTTON_LABELS["back"]["sr"].startswith("◀️")
    assert BUTTON_LABELS["close"]["sr"].startswith("❌")
