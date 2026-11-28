import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class SchedulerState(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """When each background task last ran for a user (also the lock that prevents duplicate runs)."""

    __tablename__ = "scheduler_state"
    __table_args__ = (UniqueConstraint("user_id", "task", name="uq_scheduler_state_user_task"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    task: Mapped[str] = mapped_column(String(30), nullable=False)    # discovery / apply / inbox / daily_summary
    last_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[str | None] = mapped_column(String(20))      # RUNNING / OK / FAILED / SKIPPED
    last_message: Mapped[str | None] = mapped_column(String(1000))
    running_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
