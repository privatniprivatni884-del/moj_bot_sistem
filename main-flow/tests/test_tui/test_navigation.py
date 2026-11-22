# tests/test_tui/test_navigation.py
import pytest
from main_flow.tui.app import MainFlowApp


def _get_stage_text(stage_bar) -> str:
    """Extract the current stage text from StageBar's child widgets."""
    # StageBar yields multiple Static children with class "stage-item"
    # Find the one with the current stage marker (▸)
    for child in stage_bar.query(".stage-item"):
        if child.content and "▸" in child.content:
            return child.content
    return ""


@pytest.mark.asyncio
async def test_tui_stage_navigation():
    app = MainFlowApp()
    async with app.run_test() as pilot:
        # Start at GRILL stage
        stage_bar = app.query_one("#stage-bar")
        assert stage_bar.current_stage == 0
        # Verify UI renders stage name
        assert "GRILL" in _get_stage_text(stage_bar)

        # Press right arrow to advance
        await pilot.press("right")
        # Should advance to SPEC stage
        assert stage_bar.current_stage == 1
        assert "SPEC" in _get_stage_text(stage_bar)

        # Press right again
        await pilot.press("right")
        # Should advance to TICKETS stage
        assert stage_bar.current_stage == 2
        assert "TICKETS" in _get_stage_text(stage_bar)

        # Press right again
        await pilot.press("right")
        # Should advance to IMPLEMENT stage
        assert stage_bar.current_stage == 3
        assert "IMPLEMENT" in _get_stage_text(stage_bar)

        # Press right at last stage - should stay at IMPLEMENT
        await pilot.press("right")
        assert stage_bar.current_stage == 3
        assert "IMPLEMENT" in _get_stage_text(stage_bar)

        # Press left to go back
        await pilot.press("left")
        assert stage_bar.current_stage == 2
        assert "TICKETS" in _get_stage_text(stage_bar)

        await pilot.press("left")
        assert stage_bar.current_stage == 1
        assert "SPEC" in _get_stage_text(stage_bar)

        await pilot.press("left")
        assert stage_bar.current_stage == 0
        assert "GRILL" in _get_stage_text(stage_bar)

        # Press left at first stage - should stay at GRILL
        await pilot.press("left")
        assert stage_bar.current_stage == 0
        assert "GRILL" in _get_stage_text(stage_bar)


@pytest.mark.asyncio
async def test_tui_stage_bar_widget():
    """Test that StageBar widget updates correctly."""
    app = MainFlowApp()
    async with app.run_test():
        # Test top stage bar
        stage_bar = app.query_one("#stage-bar")
        assert stage_bar.current_stage == 0

        # Test left panel stage list
        stage_list = app.query_one("#stage-list")
        assert stage_list.current_stage == 0

        # Advance stage
        app.advance_stage()
        assert stage_bar.current_stage == 1
        assert stage_list.current_stage == 1

        # Go back
        app.go_back_stage()
        assert stage_bar.current_stage == 0
        assert stage_list.current_stage == 0
