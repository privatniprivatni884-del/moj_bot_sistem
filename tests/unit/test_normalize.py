from src.father.selfimprove.normalize import normalize_for_counter, normalize_question


def test_normalize_question_basic():
    assert normalize_question("Koliko kosta sisanje?") == "koliko kosta sisanje"
    assert normalize_question("KOЛИКО КОСТА ŠИШАЊЕ???") == "koliko kosta sisanje"
    assert normalize_question("  Koliko   kosta   sisanje  ") == "koliko kosta sisanje"
    assert normalize_question("Cena, usluge!") == "cena usluge"


def test_normalize_question_diacritics():
    assert normalize_question("Šišanje") == "sisanje"
    assert normalize_question("Čokolada") == "cokolada"
    assert normalize_question("Želja") == "zelja"
    assert normalize_question("Đurađ") == "durad"
    assert normalize_question("Ćirilica") == "cirilica"


def test_normalize_for_counter():
    assert normalize_for_counter("Koliko kosta sisanje?", "price", "sr") == "sr:price:koliko kosta sisanje"
    assert normalize_for_counter("How much is haircut?", "price", "en") == "en:price:how much is haircut"
    assert normalize_for_counter("Gde ste?", "location", "sr") == "sr:location:gde ste"
