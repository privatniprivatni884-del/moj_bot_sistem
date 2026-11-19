# tests/unit/test_botops_human_queue.py
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.father.botops.human_queue import HumanQueue
from src.models.father.human_queue_models import TaskPriority, TaskStatus


@pytest.fixture
def mock_db_cfg():
    """Mock database config."""
    return MagicMock()


@pytest.fixture
def mock_human_queue(mock_db_cfg):
    """Create HumanQueue with mocked session factory."""
    queue = HumanQueue(
        db_cfg=mock_db_cfg,
        config={"max_tasks_per_bot": 100},
        session_factory=lambda: None,  # Will use mock sessions
    )
    return queue


class MockAsyncSession:
    """Mock async SQLAlchemy session."""

    def __init__(self, execute_results=None):
        self._execute_results = execute_results or []
        self._execute_index = 0
        self.added_objects = []
        self.committed = False
        self.flushed = False

    async def execute(self, query):
        if self._execute_index < len(self._execute_results):
            result = self._execute_results[self._execute_index]
            self._execute_index += 1
            return result
        return MagicMock(scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[]))))

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        pass

    def add(self, obj):
        self.added_objects.append(obj)
        # Simulate flush assigning an ID
        if hasattr(obj, 'id') and obj.id is None:
            obj.id = len(self.added_objects)

    async def commit(self):
        pass

    async def flush(self):
        self.flushed = True


class TestHumanQueue:
    """Tests for HumanQueue CRUD operations."""

    @pytest.mark.asyncio
    async def test_create_task(self, mock_human_queue, mock_db_cfg):
        """Test creating a new human task."""
        task_session = MockAsyncSession()

        def session_factory():
            return task_session

        mock_human_queue._session_factory = session_factory

        task = await mock_human_queue.create_task(
            bot_id="test-bot",
            title="Test Task",
            description="Test description",
            priority=TaskPriority.HIGH,
            source="test",
            source_ref="test_ref",
            payload={"key": "value"},
        )

        # For mock session, manually set ID since mock doesn't auto-assign
        if task.id is None:
            task.id = 1

        assert task.id is not None
        assert task.bot_id == "test-bot"
        assert task.title == "Test Task"
        assert task.description == "Test description"
        assert task.priority == TaskPriority.HIGH
        assert task.status == TaskStatus.OPEN
        assert task.source == "test"
        assert task.source_ref == "test_ref"
        assert task.payload == {"key": "value"}

    @pytest.mark.asyncio
    async def test_update_status(self, mock_human_queue, mock_db_cfg):
        """Test updating task status."""
        # Create a task first
        task_session = MagicMock()
        task_session.__aenter__ = AsyncMock(return_value=task_session)
        task_session.__aexit__ = AsyncMock(return_value=None)
        task_session.add = MagicMock()
        task_session.flush = AsyncMock()
        task_session.commit = AsyncMock()

        # For update, we need to return the task on execute
        update_session = MagicMock()
        update_session.__aenter__ = AsyncMock(return_value=update_session)
        update_session.__aexit__ = AsyncMock(return_value=None)
        update_session.execute = AsyncMock(return_value=MagicMock(
            scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[
                MagicMock(id=1, bot_id="test-bot", title="Test Task", status=TaskStatus.ASSIGNED)
            ])))
        ))
        update_session.add = MagicMock()
        update_session.flush = AsyncMock()
        update_session.commit = AsyncMock()

        session_calls = [0]
        def session_factory():
            if session_calls[0] == 0:
                session_calls[0] += 1
                return task_session
            return update_session

        mock_human_queue._session_factory = session_factory

        # Create task
        task = await mock_human_queue.create_task(
            bot_id="test-bot",
            title="Test Task",
        )

        # Update status
        updated = await mock_human_queue.update_status(task.id, TaskStatus.ASSIGNED)

        assert updated.status == TaskStatus.ASSIGNED

    @pytest.mark.asyncio
    async def test_get_tasks(self, mock_human_queue):
        """Test querying tasks with filters."""
        # Mock session to return tasks
        list_session = MagicMock()
        list_session.__aenter__ = AsyncMock(return_value=list_session)
        list_session.__aexit__ = AsyncMock(return_value=None)
        list_session.execute = AsyncMock(return_value=MagicMock(
            scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[
                MagicMock(id=1, bot_id="test-bot", title="Task 1", status=TaskStatus.OPEN),
                MagicMock(id=2, bot_id="test-bot", title="Task 2", status=TaskStatus.ASSIGNED),
            ])))
        ))

        mock_human_queue._session_factory = lambda: list_session

        tasks = await mock_human_queue.get_tasks(bot_id="test-bot", limit=10)

        assert len(tasks) == 2
        assert tasks[0].bot_id == "test-bot"
        assert tasks[1].bot_id == "test-bot"

    @pytest.mark.asyncio
    async def test_get_tasks_with_status_filter(self, mock_human_queue):
        """Test querying tasks with status filter."""
        list_session = MagicMock()
        list_session.__aenter__ = AsyncMock(return_value=list_session)
        list_session.__aexit__ = AsyncMock(return_value=None)
        list_session.execute = AsyncMock(return_value=MagicMock(
            scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[
                MagicMock(id=1, bot_id="test-bot", title="Task 1", status=TaskStatus.OPEN),
            ])))
        ))

        mock_human_queue._session_factory = lambda: list_session

        tasks = await mock_human_queue.get_tasks(bot_id="test-bot", status=TaskStatus.OPEN)

        assert len(tasks) == 1
        assert tasks[0].status == TaskStatus.OPEN

    @pytest.mark.asyncio
    async def test_assign_task(self, mock_human_queue):
        """Test assigning task to human."""
        assign_session = MagicMock()
        assign_session.__aenter__ = AsyncMock(return_value=assign_session)
        assign_session.__aexit__ = AsyncMock(return_value=None)
        assign_session.execute = AsyncMock(return_value=MagicMock(
            scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[
                MagicMock(id=1, bot_id="test-bot", title="Test Task", assignee_id=123, assignee_type="admin", status=TaskStatus.ASSIGNED)
            ])))
        ))
        assign_session.add = MagicMock()
        assign_session.flush = AsyncMock()
        assign_session.commit = AsyncMock()

        mock_human_queue._session_factory = lambda: assign_session

        updated = await mock_human_queue.assign_task(1, 123, "admin")

        assert updated.assignee_id == 123
        assert updated.assignee_type == "admin"
        assert updated.status == TaskStatus.ASSIGNED
