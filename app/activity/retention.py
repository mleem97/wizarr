"""History retention setting for activity data.

The daily cleanup job deletes activity sessions older than the retention
window. The window is a stored setting, so an admin can change it in the
activity settings. ``0`` keeps the history forever. When no setting is stored,
``ACTIVITY_HISTORY_KEEP_FOR`` (from the environment) is the fallback, and the
default stays 90 days.
"""

from __future__ import annotations

import os

import structlog
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models import Settings

ACTIVITY_HISTORY_RETENTION_SETTING = "activity_history_retention_days"
ACTIVITY_HISTORY_RETENTION_ENV = "ACTIVITY_HISTORY_KEEP_FOR"
DEFAULT_ACTIVITY_HISTORY_RETENTION_DAYS = 90

logger = structlog.get_logger(__name__)


def _parse_retention_days(value: str | None) -> int | None:
    """Return a day count, or None when the value is not a number.

    A negative value means keep forever, like ``0``.
    """
    if value is None:
        return None

    try:
        days = int(str(value).strip())
    except (TypeError, ValueError):
        return None

    return max(days, 0)


def get_activity_history_retention_days() -> int:
    """Return the days of activity history to keep; ``0`` keeps it forever.

    A stored setting wins over the environment, which wins over the default.
    """
    try:
        setting = Settings.query.filter_by(
            key=ACTIVITY_HISTORY_RETENTION_SETTING
        ).first()
    except (RuntimeError, SQLAlchemyError) as exc:
        logger.warning("activity_retention_setting_load_failed", error=str(exc))
        return DEFAULT_ACTIVITY_HISTORY_RETENTION_DAYS

    if setting is not None:
        days = _parse_retention_days(setting.value)
        if days is not None:
            return days
        logger.warning("activity_retention_setting_invalid", value=setting.value)

    env_days = _parse_retention_days(os.getenv(ACTIVITY_HISTORY_RETENTION_ENV))
    if env_days is not None:
        return env_days

    return DEFAULT_ACTIVITY_HISTORY_RETENTION_DAYS


def set_activity_history_retention_days(days: int) -> int:
    """Store the history retention; ``0`` keeps the history forever."""
    days = max(int(days), 0)
    setting = Settings.query.filter_by(key=ACTIVITY_HISTORY_RETENTION_SETTING).first()

    if setting is None:
        db.session.add(
            Settings(key=ACTIVITY_HISTORY_RETENTION_SETTING, value=str(days))
        )
    else:
        setting.value = str(days)

    db.session.commit()
    return days


__all__ = [
    "ACTIVITY_HISTORY_RETENTION_ENV",
    "ACTIVITY_HISTORY_RETENTION_SETTING",
    "DEFAULT_ACTIVITY_HISTORY_RETENTION_DAYS",
    "get_activity_history_retention_days",
    "set_activity_history_retention_days",
]
