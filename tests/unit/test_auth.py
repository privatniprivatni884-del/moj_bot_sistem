from __future__ import annotations

from src.services.auth import UserScope, resolve_scope


class TestResolveScope:
    def test_owner_match(self):
        assert resolve_scope(123, owner_id=123) == UserScope.OWNER

    def test_client_no_match(self):
        assert resolve_scope(456, owner_id=123) == UserScope.CLIENT

    def test_client_no_owner_id(self):
        assert resolve_scope(123, owner_id=None) == UserScope.CLIENT

    def test_owner_zero_id(self):
        assert resolve_scope(0, owner_id=0) == UserScope.OWNER
