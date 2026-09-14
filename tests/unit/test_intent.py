from src.father.selfimprove.intent import detect_intent


def test_detect_price_intent():
    assert detect_intent("koliko kosta friziranje") == "price"
    assert detect_intent("cena usluge") == "price"
    assert detect_intent("how much does it cost") == "price"


def test_detect_location_intent():
    assert detect_intent("gde se nalazite") == "location"
    assert detect_intent("koja je adresa") == "location"
    assert detect_intent("where are you located") == "location"


def test_detect_schedule_intent():
    assert detect_intent("kada radite") == "schedule"
    assert detect_intent("radno vreme") == "schedule"
    assert detect_intent("what are your opening hours") == "schedule"


def test_detect_other_intent():
    assert detect_intent("zdravo") == "other"
    assert detect_intent("hello") == "other"

import os

from src.father.selfimprove.intent import language_detect


def test_language_detect_cyrillic():
    result = language_detect("Колико кошта шишање?")
    assert result == "sr"


def test_language_detect_latin_default():
    os.environ["PROACTIVE_KB_DEFAULT_LANGUAGE"] = "sr"
    assert language_detect("koliko kosta sisanje?") == "sr"


def test_language_detect_env_default():
    os.environ["PROACTIVE_KB_DEFAULT_LANGUAGE"] = "en"
    assert language_detect("how much is haircut?") == "en"
