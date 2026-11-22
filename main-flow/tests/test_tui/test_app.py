# tests/test_tui/test_app.py
import pytest
from main_flow.tui.app import MainFlowApp
from textual.app import App


@pytest.mark.asyncio
async def test_app_mounts():
    app = MainFlowApp()
    async with app.run_test():
        assert isinstance(app, App)
        # Stage bar should be present
        stage_bar = app.query_one("#stage-bar")
        assert stage_bar is not None

