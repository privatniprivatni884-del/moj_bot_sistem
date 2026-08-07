from __future__ import annotations

from unittest.mock import MagicMock, patch

from src.services.currency import (
    _fetch_live_rate,
    _format_number,
    convert_from_base,
    convert_to_base,
    format_price,
    get_conversion_rate,
)


def _cfg(base="EUR", display="RSD", rate=None, language="sr"):
    bot = type(
        "Bot",
        (),
        {
            "base_currency": base,
            "display_currency": display,
            "currency_rate": rate,
            "language": language,
        },
    )()
    return type("Cfg", (), {"bot": bot})()


class TestFormatNumber:
    def test_integer_sr(self):
        assert _format_number(1500.0, "sr") == "1.500"

    def test_integer_non_sr(self):
        assert _format_number(1500.0, "en") == "1,500"

    def test_decimal_sr(self):
        assert _format_number(13.5, "sr") == "13,50"

    def test_decimal_non_sr(self):
        assert _format_number(13.5, "en") == "13.50"

    def test_small_decimal(self):
        assert _format_number(0.004, "sr") == "0"


class TestGetConversionRate:
    async def test_same_currency_returns_one(self):
        assert await get_conversion_rate("EUR", "eur") == 1.0

    @patch("src.services.currency._fetch_live_rate", return_value=117.5)
    async def test_live_rate_used(self, mock_fetch):
        assert await get_conversion_rate("EUR", "RSD") == 117.5
        mock_fetch.assert_awaited_once_with("EUR", "RSD")

    @patch("src.services.currency._fetch_live_rate", return_value=None)
    async def test_fixed_rate_fallback(self, mock_fetch):
        assert await get_conversion_rate("EUR", "RSD", fixed_rate=118.0) == 118.0

    @patch("src.services.currency._fetch_live_rate", return_value=None)
    async def test_no_fixed_rate_falls_back_to_one(self, mock_fetch):
        assert await get_conversion_rate("EUR", "RSD") == 1.0

    async def test_cache_hit_skips_fetch(self):
        with patch("src.services.currency._fetch_live_rate", return_value=120.0):
            await get_conversion_rate("EUR", "RSD")
        with patch("src.services.currency._fetch_live_rate", return_value=None) as mock_fetch2:
            assert await get_conversion_rate("EUR", "RSD") == 120.0
            mock_fetch2.assert_not_awaited()


class TestConvert:
    @patch("src.services.currency._fetch_live_rate", return_value=117.5)
    async def test_from_base(self, mock_fetch):
        cfg = _cfg()
        assert await convert_from_base(2.0, cfg) == 235.0

    @patch("src.services.currency._fetch_live_rate", return_value=117.5)
    async def test_to_base(self, mock_fetch):
        cfg = _cfg()
        assert await convert_to_base(235.0, cfg) == 2.0

    @patch("src.services.currency._fetch_live_rate", return_value=None)
    async def test_to_base_no_rate_returns_input(self, mock_fetch):
        cfg = _cfg(rate=None)
        assert await convert_to_base(235.0, cfg) == 235.0

    async def test_to_base_same_currency(self):
        cfg = _cfg(base="RSD", display="RSD")
        assert await convert_to_base(235.0, cfg) == 235.0


class TestFormatPrice:
    @patch("src.services.currency._fetch_live_rate", return_value=117.5)
    async def test_rsd_format(self, mock_fetch):
        cfg = _cfg()
        assert await format_price(1.0, cfg) == "117,50 RSD"

    @patch("src.services.currency._fetch_live_rate", return_value=None)
    async def test_fixed_rate_format(self, mock_fetch):
        cfg = _cfg(rate=118.0)
        assert await format_price(2.0, cfg) == "236 RSD"

    @patch("src.services.currency._fetch_live_rate", return_value=117.5)
    async def test_same_currency_uses_symbol(self, mock_fetch):
        cfg = _cfg(base="EUR", display="EUR")
        assert await format_price(15.0, cfg) == "15 €"


class TestFetchLiveRate:
    @patch("src.services.currency.asyncio.to_thread")
    async def test_delegates_sync_http_to_thread(self, mock_to_thread):
        mock_to_thread.side_effect = lambda fn, *a, **k: fn(*a, **k)
        with patch("src.services.currency.urlopen") as mock_urlopen:
            resp = MagicMock()
            resp.read.return_value = b'{"rates": {"RSD": 117.5}}'
            resp.__enter__.return_value = resp
            mock_urlopen.return_value = resp
            result = await _fetch_live_rate("EUR", "RSD")
        assert result == 117.5
        mock_to_thread.assert_awaited_once()
        mock_urlopen.assert_called_once()

    @patch("src.services.currency.asyncio.to_thread")
    async def test_returns_none_on_dns_error(self, mock_to_thread):
        mock_to_thread.side_effect = lambda fn, *a, **k: fn(*a, **k)
        with patch(
            "src.services.currency.urlopen",
            side_effect=OSError("Temporary failure in name resolution"),
        ):
            result = await _fetch_live_rate("EUR", "RSD")
        assert result is None
