from __future__ import annotations

from datetime import datetime, timezone

from src.services.question_utils import is_quiet_hours, normalize_question


class TestNormalizeQuestion:
    def test_lowercases_and_strips_punctuation(self):
        assert normalize_question("Šta radite sutra?") == "sta radite sutra"

    def test_transliterates_diacritics(self):
        assert normalize_question("čćžšđ") == "cczsdj"

    def test_collapses_whitespace(self):
        assert normalize_question("  koliko   kosta   sisanje  ") == "koliko kosta sisanje"

    def test_empty_input(self):
        assert normalize_question("") == ""
        assert normalize_question(None) == ""

    def test_truncates_to_max_len(self):
        out = normalize_question("a" * 1000, max_len=10)
        assert len(out) == 10

    def test_keeps_alnum_and_spaces(self):
        assert normalize_question("Termin 3. jul u 15h!") == "termin 3 jul u 15h"


class TestIsQuietHours:
    def test_before_start_not_quiet(self):
        assert not is_quiet_hours(datetime(2026, 8, 6, 21, 0, tzinfo=timezone.utc))

    def test_at_start_quiet(self):
        assert is_quiet_hours(datetime(2026, 8, 6, 22, 0, tzinfo=timezone.utc))

    def test_late_night_quiet(self):
        assert is_quiet_hours(datetime(2026, 8, 6, 2, 0, tzinfo=timezone.utc))

    def test_early_morning_quiet(self):
        assert is_quiet_hours(datetime(2026, 8, 6, 8, 0, tzinfo=timezone.utc))

    def test_at_end_not_quiet(self):
        assert not is_quiet_hours(datetime(2026, 8, 6, 9, 0, tzinfo=timezone.utc))

    def test_midday_not_quiet(self):
        assert not is_quiet_hours(datetime(2026, 8, 6, 13, 0, tzinfo=timezone.utc))

    def test_naive_datetime_treated_as_utc(self):
        assert is_quiet_hours(datetime(2026, 8, 6, 23, 30))
