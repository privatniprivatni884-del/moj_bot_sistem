# tests/unit/test_health_endpoint.py
import json
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp.test_utils import make_mocked_request


async def test_health_check_success():
    from src.godfather.routes.web_ui import health_check

    request = make_mocked_request("GET", "/health", app={"db_cfg": MagicMock()})
    request.session = {"user_id": "admin"}

    mock_session = AsyncMock()
    mock_session.execute = AsyncMock()

    mock_cm = AsyncMock()
    mock_cm.__aenter__.return_value = mock_session
    mock_cm.__aexit__.return_value = None

    mock_sm = MagicMock(return_value=mock_cm)

    with patch("src.godfather.routes.web_ui.get_sessionmaker", return_value=mock_sm):
        with patch("src.godfather.auth.verify_session_cookie", return_value=True):
            resp = await health_check(request)

    assert resp.status == 200
    data = json.loads(resp.body)
    assert data["status"] == "ok"
    assert data["db"] is True


async def test_health_check_db_failure():
    from src.godfather.routes.web_ui import health_check

    request = make_mocked_request("GET", "/health", app={"db_cfg": MagicMock()})
    request.session = {"user_id": "admin"}

    mock_session = AsyncMock()
    mock_session.execute.side_effect = Exception("DB down")

    mock_cm = AsyncMock()
    mock_cm.__aenter__.return_value = mock_session
    mock_cm.__aexit__.return_value = None

    mock_sm = MagicMock(return_value=mock_cm)

    with patch("src.godfather.routes.web_ui.get_sessionmaker", return_value=mock_sm):
        with patch("src.godfather.auth.verify_session_cookie", return_value=True):
            resp = await health_check(request)

    assert resp.status == 503
    data = json.loads(resp.body)
    assert data["status"] == "degraded"
    assert data["db"] is False
