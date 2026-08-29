from src.father.selfimprove import (
    detect_missing_services,
    is_compatible,
    mine_patterns,
    propagate_kb_answer,
    resolve_answers,
    template_family,
)


def test_cross_bot_exports():
    assert callable(mine_patterns)
    assert callable(detect_missing_services)
    assert callable(propagate_kb_answer)
    assert callable(resolve_answers)
    assert callable(template_family)
    assert callable(is_compatible)
