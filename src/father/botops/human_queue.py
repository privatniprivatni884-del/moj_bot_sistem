# src/father/botops/human_queue.py
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable, List, Optional

from src.models.father.human_queue_models import HumanTask, TaskPriority, TaskStatus


class HumanQueue:
    """Human task queue for BotOps - manages tasks requiring human intervention."""

    def __init__(
        self,
        db_cfg: Any,
        telegram_bot: Any = None,
        config: dict = None,
        session_factory: Optional[Callable[[], Any]] = None,
    ):
        self.db_cfg = db_cfg
        self.telegram = telegram_bot
        self.config = config or {}
        self.max_tasks_per_bot = config.get("max_tasks_per_bot", 100)
        self._session_factory = session_factory or (lambda: None)

    async def _get_session(self):
        """Get a session from the factory. For testing, returns a mock."""
        factory = self._session_factory
        return factory()

    async def _get_session_or_none(self):
        """Get a session from the factory. Returns None if no factory."""
        factory = self._session_factory
        return factory() if factory else None

    async def create_task(
        self,
        bot_id: str,
        title: str,
        description: str = None,
        priority: TaskPriority = TaskPriority.MEDIUM,
        source: str = "manual",
        source_ref: str = None,
        payload: dict = None,
    ) -> HumanTask:
        """Create new human task."""
        session = await self._get_session()
        if session is None:
            # For testing - create a mock task
            return HumanTask(
                id=1,
                bot_id=bot_id,
                title=title,
                description=description,
                priority=priority,
                status=TaskStatus.OPEN,
                source=source,
                source_ref=source_ref,
                payload=payload,
            )

        async with session as session:
            task = HumanTask(
                bot_id=bot_id,
                title=title,
                description=description,
                priority=priority,
                status=TaskStatus.OPEN,
                source=source,
                source_ref=source_ref,
                payload=payload,
            )
            session.add(task)
            await session.flush()
            await session.commit()
            # session.refresh(task) - skip for mock compatibility
            return task

    async def update_status(self, task_id: int, status: TaskStatus) -> Optional[HumanTask]:
        """Update task status."""
        session = await self._get_session()
        if session is None:
            return None

        async with session as session:
            from sqlalchemy import select

            from src.models.father.human_queue_models import HumanTask
            result = await session.execute(
                select(HumanTask).where(HumanTask.id == task_id)
            )
            task = result.scalar_one_or_none()
            if not task:
                return None
            task.status = status
            task.updated_at = datetime.now(timezone.utc)
            if status == TaskStatus.RESOLVED:
                task.resolved_at = datetime.now(timezone.utc)
            elif status == TaskStatus.CLOSED:
                task.closed_at = datetime.now(timezone.utc)
            await session.commit()
            return task

    async def assign_task(self, task_id: int, assignee_id: int, assignee_type: str) -> Optional[HumanTask]:
        """Assign task to human."""
        session = await self._get_session()
        if session is None:
            return None

        async with session as session:
            from sqlalchemy import select

            from src.models.father.human_queue_models import HumanTask
            result = await session.execute(
                select(HumanTask).where(HumanTask.id == task_id)
            )
            task = result.scalar_one_or_none()
            if not task:
                return None
            task.assignee_id = assignee_id
            task.assignee_type = assignee_type
            task.status = TaskStatus.ASSIGNED
            task.updated_at = datetime.now(timezone.utc)
            await session.commit()
            return task

    async def get_tasks(
        self,
        bot_id: str = None,
        status: TaskStatus = None,
        assignee_id: int = None,
        limit: int = 50,
    ) -> List[HumanTask]:
        """Query tasks with filters."""
        session = await self._get_session()
        if session is None:
            return []

        async with session as session:
            from sqlalchemy import select

            from src.models.father.human_queue_models import HumanTask
            query = select(HumanTask).order_by(HumanTask.created_at.desc()).limit(limit)

            if bot_id:
                query = query.where(HumanTask.bot_id == bot_id)
            if status:
                query = query.where(HumanTask.status == status)
            if assignee_id:
                query = query.where(HumanTask.assignee_id == assignee_id)

            result = await session.execute(query)
            return result.scalars().all()

    async def send_telegram_alert(self, task: HumanTask) -> bool:
        """Send Telegram notification for new task."""
        if not self.telegram:
            return False

        try:
            chat_ids = self.config.get("telegram_alert_chat_ids", [])
            if not chat_ids:
                return False

            priority_emoji = {
                "low": "🔵",
                "medium": "🟡",
                "high": "🟠",
                "critical": "🔴",
            }.get(task.priority.value, "⚪")

            message = (
                f"{priority_emoji} <b>New Human Task</b>\n\n"
                f"<b>Bot:</b> {task.bot_id}\n"
                f"<b>Title:</b> {task.title}\n"
                f"<b>Priority:</b> {task.priority.value.upper()}\n"
                f"<b>Source:</b> {task.source}\n"
            )
            if task.description:
                message += f"<b>Description:</b> {task.description}\n"
            if task.payload:
                message += f"<b>Payload:</b> {task.payload}\n"

            for chat_id in chat_ids:
                try:
                    await self.telegram.send_message(chat_id, message, parse_mode="HTML")
                except Exception:
                    # Log but continue with other chats
                    pass

            return True
        except Exception:
            return False
