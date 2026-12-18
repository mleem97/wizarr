"""History retention setting for the activity cleanup."""

from datetime import UTC, datetime, timedelta

import pytest

from app.activity.retention import (
    ACTIVITY_HISTORY_RETENTION_ENV,
    ACTIVITY_HISTORY_RETENTION_SETTING,
    DEFAULT_ACTIVITY_HISTORY_RETENTION_DAYS,
    get_activity_history_retention_days,
    set_activity_history_retention_days,
)
from app.extensions import db
from app.models import ActivitySession, Settings
from app.services.activity.maintenance import ActivityMaintenanceService
from app.tasks.activity import cleanup_old_activity_task
from tests.activity.conftest import add_session


def _add_days_old_session(server, session_id: str, days: int) -> ActivitySession:
    return add_session(
        server.id, session_id, datetime.now(UTC) - timedelta(days=days)
    )


def test_retention_defaults_to_90_days(app, session, monkeypatch):
    monkeypatch.delenv(ACTIVITY_HISTORY_RETENTION_ENV, raising=False)

    with app.app_context():
        assert DEFAULT_ACTIVITY_HISTORY_RETENTION_DAYS == 90
        assert get_activity_history_retention_days() == 90


def test_retention_setting_is_persistent(app, session, monkeypatch):
    monkeypatch.delenv(ACTIVITY_HISTORY_RETENTION_ENV, raising=False)

    with app.app_context():
        assert set_activity_history_retention_days(30) == 30

        setting = Settings.query.filter_by(
            key=ACTIVITY_HISTORY_RETENTION_SETTING
        ).one()
        assert setting.value == "30"
        assert get_activity_history_retention_days() == 30


def test_environment_sets_the_default_until_a_setting_exists(app, session, monkeypatch):
    monkeypatch.setenv(ACTIVITY_HISTORY_RETENTION_ENV, "0")

    with app.app_context():
        assert get_activity_history_retention_days() == 0

        set_activity_history_retention_days(45)
        assert get_activity_history_retention_days() == 45


@pytest.mark.parametrize("stored", ["not-a-number", ""])
def test_invalid_setting_falls_back_to_90_days(app, session, monkeypatch, stored):
    monkeypatch.delenv(ACTIVITY_HISTORY_RETENTION_ENV, raising=False)

    with app.app_context():
        db.session.add(
            Settings(key=ACTIVITY_HISTORY_RETENTION_SETTING, value=stored)
        )
        db.session.commit()

        assert get_activity_history_retention_days() == 90


def test_negative_retention_means_keep_forever(app, session):
    with app.app_context():
        set_activity_history_retention_days(-5)
        assert get_activity_history_retention_days() == 0


def test_cleanup_task_defaults_to_90_days(app, session, server, monkeypatch):
    monkeypatch.delenv(ACTIVITY_HISTORY_RETENTION_ENV, raising=False)

    with app.app_context():
        _add_days_old_session(server, "recent", 60)
        _add_days_old_session(server, "old", 120)
        db.session.commit()

        assert cleanup_old_activity_task(app) == 1
        assert [row.session_id for row in ActivitySession.query.all()] == ["recent"]


def test_cleanup_task_uses_configured_retention(app, session, server):
    with app.app_context():
        set_activity_history_retention_days(30)
        _add_days_old_session(server, "recent", 10)
        _add_days_old_session(server, "old", 60)
        db.session.commit()

        assert cleanup_old_activity_task(app) == 1
        assert [row.session_id for row in ActivitySession.query.all()] == ["recent"]


def test_zero_retention_keeps_history(app, session, server):
    with app.app_context():
        set_activity_history_retention_days(0)
        _add_days_old_session(server, "old", 365)
        db.session.commit()

        assert cleanup_old_activity_task(app) == 0
        assert ActivitySession.query.count() == 1


def test_maintenance_service_keeps_history_for_zero_days(app, session, server):
    with app.app_context():
        _add_days_old_session(server, "old", 365)
        db.session.commit()

        assert ActivityMaintenanceService().cleanup_old_activity(0) == 0
        assert ActivitySession.query.count() == 1


def test_activity_settings_saves_retention(admin_client, app, session):
    response = admin_client.post(
        "/activity/settings",
        data={"action": "set_retention", "retention_days": "30"},
        headers={"HX-Request": "true"},
    )

    assert response.status_code == 200
    assert "30 days" in response.get_data(as_text=True)
    with app.app_context():
        assert get_activity_history_retention_days() == 30


def test_activity_settings_rejects_invalid_retention(admin_client, app, session):
    response = admin_client.post(
        "/activity/settings",
        data={"action": "set_retention", "retention_days": "many"},
        headers={"HX-Request": "true"},
    )

    assert response.status_code == 200
    assert "whole number of days" in response.get_data(as_text=True)
    with app.app_context():
        assert get_activity_history_retention_days() == 90
