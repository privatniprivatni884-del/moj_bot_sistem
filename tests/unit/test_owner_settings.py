async def test_owner_settings_roundtrip():
    from unittest.mock import AsyncMock, MagicMock

    from src.services.owner_settings import get_owner_is_worker, set_owner_is_worker

    session = AsyncMock()
    session.__aenter__.return_value = session
    sm = MagicMock(return_value=session)

    owner = MagicMock()
    owner.is_worker = False
    result = MagicMock()
    result.scalar_one_or_none.return_value = owner
    session.execute = AsyncMock(return_value=result)

    await set_owner_is_worker(sm, 1, True)
    assert owner.is_worker is True
    assert (await get_owner_is_worker(sm, 1)) is True


async def test_owner_settings_owner_missing():
    from unittest.mock import AsyncMock, MagicMock

    from src.services.owner_settings import get_owner_is_worker, set_owner_is_worker

    session = AsyncMock()
    session.__aenter__.return_value = session
    sm = MagicMock(return_value=session)
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    session.execute = AsyncMock(return_value=result)

    assert (await get_owner_is_worker(sm, 999)) is False
    await set_owner_is_worker(sm, 999, True)
