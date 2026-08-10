from src.bot.child.ui_labels import BUTTON_LABELS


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
