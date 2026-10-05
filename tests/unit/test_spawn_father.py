"""Tests for spawn_father signature and behavior."""

import inspect
import pytest
from src.godfather.orchestrator.spawn import spawn_father


async def test_spawn_father_signature_accepts_optional_args():
    """Test that spawn_father accepts optional procs parameter."""
    from src.godfather.orchestrator.spawn import spawn_father
    import inspect
    
    sig = inspect.signature(spawn_father)
    params = list(sig.parameters.keys())
    assert params == ['db_cfg', 'father_id', 'schema_name', 'port', 'procs']
    assert sig.parameters['father_id'].default is None
    assert sig.parameters['schema_name'].default is None
    assert sig.parameters['port'].default is None
    assert sig.parameters['procs'].default is None


async def test_spawn_father_signature_accepts_procs_kwarg():
    """Test that spawn_father accepts procs as keyword argument."""
    from src.godfather.orchestrator.spawn import spawn_father
    import inspect
    
    sig = inspect.signature(spawn_father)
    params = sig.parameters
    
    # Check that procs parameter exists and has default None
    assert 'procs' in sig.parameters
    assert sig.parameters['procs'].default is None
    
    # Verify all parameters have correct defaults
    assert sig.parameters['father_id'].default is None
    assert sig.parameters['schema_name'].default is None
    assert sig.parameters['port'].default is None
    assert sig.parameters['procs'].default is None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
