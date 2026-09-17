from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.fixture
def cfg():
    return MagicMock()


@pytest.fixture
def mock_db():
    res = MagicMock()
    session = AsyncMock()
    session.execute = AsyncMock(return_value=res)
    session.commit = AsyncMock()
    cm = AsyncMock()
    cm.__aenter__.return_value = session
    sm = MagicMock(return_value=cm)
    with (
        patch("src.godfather.services_reports.get_sessionmaker", return_value=sm),
        patch(
            "src.godfather.feature_requests.get_sessionmaker", return_value=sm
        ),
    ):
        yield sm, cm, session, res


class TestGetAllFathers:
    async def test_returns_list_of_fathers(self, mock_db, cfg):
        from src.godfather.services import get_all_fathers

        sm, cm, session, res = mock_db
        father = MagicMock()
        father.configure_mock(
            father_id="F1",
            name="Alpha",
            status="active",
            is_active=True,
            child_bot_count=3,
            last_report_at=None,
            created_at=None,
        )
        res.scalars.return_value.all.return_value = [father]
        result = await get_all_fathers(cfg)
        assert len(result) == 1
        assert result[0]["father_id"] == "F1"
        assert result[0]["name"] == "Alpha"
        assert result[0]["is_active"] is True
        assert result[0]["child_bot_count"] == 3
        assert result[0]["last_report_at"] is None

    async def test_returns_empty_list_when_no_fathers(self, mock_db, cfg):
        from src.godfather.services import get_all_fathers

        sm, cm, session, res = mock_db
        res.scalars.return_value.all.return_value = []
        result = await get_all_fathers(cfg)
        assert result == []


class TestGetFatherWithReport:
    async def test_returns_none_when_father_not_found(self, mock_db, cfg):
        from src.godfather.services import get_father_with_report

        sm, cm, session, res = mock_db
        res.scalar_one_or_none.return_value = None
        f, r = await get_father_with_report(cfg, "X")
        assert f is None
        assert r is None

    async def test_returns_father_and_report(self, mock_db, cfg):
        from src.godfather.services import get_father_with_report

        sm, cm, session, res = mock_db
        father = MagicMock()
        father.configure_mock(
            father_id="F1",
            name="Alpha",
            status="active",
            is_active=True,
            child_bot_count=3,
            created_at=None,
        )
        report = MagicMock()
        report.configure_mock(
            report_date=None,
            total_bots=5,
            total_appointments=100,
            total_revenue=5000.0,
            total_clients=50,
        )
        res_father = MagicMock()
        res_father.scalar_one_or_none.return_value = father
        res_report = MagicMock()
        res_report.scalar_one_or_none.return_value = report
        session.execute = AsyncMock(side_effect=[res_father, res_report])
        f, r = await get_father_with_report(cfg, "F1")
        assert f["father_id"] == "F1"
        assert r["total_appointments"] == 100
        assert r["total_revenue"] == 5000.0


class TestGetRecentReports:
    async def test_returns_list_of_reports(self, mock_db, cfg):
        from src.godfather.services import get_recent_reports

        sm, cm, session, res = mock_db
        report = MagicMock()
        report.configure_mock(
            id=1,
            father_id="F1",
            report_date=None,
            total_bots=5,
            total_appointments=50,
            total_revenue=2500.0,
            total_clients=25,
        )
        res.scalars.return_value.all.return_value = [report]
        result = await get_recent_reports(cfg, limit=5)
        assert len(result) == 1
        assert result[0]["father_id"] == "F1"
        assert result[0]["total_appointments"] == 50


class TestGetDashboardData:
    async def test_returns_dashboard_dict(self, mock_db, cfg):
        from src.godfather.services import get_dashboard_data

        sm, cm, session, res = mock_db
        res.scalars.return_value.all.return_value = []
        with (
            patch(
                "src.godfather.services_reports.get_all_fathers",
                return_value=[
                    {
                        "father_id": "F1",
                        "name": "Alpha",
                        "status": "active",
                        "is_active": True,
                        "child_bot_count": 3,
                        "last_report_at": None,
                        "created_at": None,
                    },
                ],
            ),
            patch(
                "src.godfather.services_reports.get_system_report_summary",
                return_value={
                    "total_appointments": 100,
                    "total_revenue": 5000.0,
                    "total_clients": 50,
                },
            ),
            patch("src.godfather.services_reports.get_pending_feature_requests", return_value=[]),
            patch(
                "src.godfather.services_reports.get_recent_reports",
                return_value=[
                    {"report_date": "2024-01-01", "father_id": "F1", "total_appointments": 50},
                ],
            ),
        ):
            result = await get_dashboard_data(cfg)
        assert result["total_fathers"] == 1
        assert result["active_fathers"] == 1
        assert result["silent_fathers"] == 0
        assert result["total_child_bots"] == 3
        assert result["total_appointments"] == 100
        assert result["total_revenue"] == 5000.0
        assert result["pending_features"] == 0
        assert len(result["recent_reports"]) == 1

    async def test_silent_fathers_uses_temporal_query(self, mock_db, cfg):
        from src.godfather.services import get_dashboard_data

        sm, cm, session, res = mock_db
        sf1 = MagicMock()
        sf1.configure_mock(father_id="F2")
        sf2 = MagicMock()
        sf2.configure_mock(father_id="F3")
        res.scalars.return_value.all.return_value = [sf1, sf2]
        with (
            patch(
                "src.godfather.services_reports.get_all_fathers",
                return_value=[
                    {
                        "father_id": "F1",
                        "name": "Active",
                        "status": "active",
                        "is_active": True,
                        "child_bot_count": 2,
                        "last_report_at": None,
                        "created_at": None,
                    },
                ],
            ),
            patch(
                "src.godfather.services_reports.get_system_report_summary",
                return_value={
                    "total_appointments": 0,
                    "total_revenue": 0,
                    "total_clients": 0,
                },
            ),
            patch("src.godfather.services_reports.get_pending_feature_requests", return_value=[]),
            patch("src.godfather.services_reports.get_recent_reports", return_value=[]),
        ):
            result = await get_dashboard_data(cfg)
        assert result["silent_fathers"] == 2


class TestGetAllFeatures:
    async def test_delegates_to_pending_feature_requests(self, cfg):
        from src.godfather.feature_requests import get_all_features

        with patch(
            "src.godfather.feature_requests.get_pending_feature_requests",
            return_value=[{"id": 1}],
        ) as mock_pfr:
            result = await get_all_features(cfg, implemented_filter=False)
        assert result == [{"id": 1}]
        mock_pfr.assert_called_once_with(cfg, implemented=False)


class TestMarkAllFeaturesImplemented:
    async def test_marks_all_unimplemented_as_implemented(self, mock_db, cfg):
        from src.godfather.feature_requests import mark_all_features_implemented

        sm, cm, session, res = mock_db
        f1 = MagicMock()
        f1.configure_mock(is_implemented=False)
        f2 = MagicMock()
        f2.configure_mock(is_implemented=False)
        res.scalars.return_value.all.return_value = [f1, f2]
        result = await mark_all_features_implemented(cfg)
        assert result["success"] is True
        assert result["count"] == 2
        assert f1.is_implemented is True
        assert f2.is_implemented is True
        session.commit.assert_awaited_once()


class TestToggleFatherStatus:
    async def test_toggles_active_to_inactive(self, mock_db, cfg):
        from src.godfather.services import toggle_father_status

        sm, cm, session, res = mock_db
        father = MagicMock()
        father.configure_mock(father_id="F1", is_active=True, status="active")
        res.scalar_one_or_none.return_value = father
        result = await toggle_father_status(cfg, "F1")
        assert result["success"] is True
        assert result["is_active"] is False
        assert father.is_active is False
        assert father.status == "inactive"

    async def test_returns_error_when_father_not_found(self, mock_db, cfg):
        from src.godfather.services import toggle_father_status

        sm, cm, session, res = mock_db
        res.scalar_one_or_none.return_value = None
        result = await toggle_father_status(cfg, "NONEXISTENT")
        assert result["success"] is False
        assert "not found" in result["error"]
