from src.father.selfimprove.template_versioning import is_compatible, template_family


def test_template_family_normalizes():
    assert template_family("Frizer") == "frizer"
    assert template_family("Kozmeticki-Salon") == "kozmetickisalon"
    assert template_family("  zubar  ") == "zubar"


def test_is_compatible_same_or_none():
    assert is_compatible("frizer", "frizer") is True
    assert is_compatible(None, None) is True
    assert is_compatible("frizer", None) is True
    assert is_compatible(None, "frizer") is True


def test_is_compatible_different():
    assert is_compatible("frizer", "zubar") is False
