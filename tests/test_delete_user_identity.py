"""Deleting an account deletes its Identity once the last account is gone.

Issue #28: deleting a user left an empty Identity row behind, because only
the unlink route cleaned those up.
"""

from unittest.mock import Mock

from app.models import Identity, MediaServer, User
from app.services.media import service


def _server(session):
    row = MediaServer(
        name="Jellyfin", server_type="jellyfin", url="http://x", api_key="k"
    )
    session.add(row)
    session.commit()
    return row


def _identity_user(session, server, username):
    identity = Identity(
        primary_username=username, primary_email=f"{username}@example.com"
    )
    session.add(identity)
    session.flush()
    user = User(
        token=f"t-{username}",
        username=username,
        email=f"{username}@example.com",
        code="INVITE0001",
        server_id=server.id,
        identity_id=identity.id,
    )
    session.add(user)
    session.commit()
    return identity, user


def _fake_client(monkeypatch):
    client = Mock()
    monkeypatch.setattr(service, "get_client_for_media_server", lambda _s: client)
    return client


def test_delete_user_deletes_the_empty_identity(session, monkeypatch):
    _fake_client(monkeypatch)
    server = _server(session)
    identity, user = _identity_user(session, server, "alice")

    service.delete_user(user.id)

    assert session.get(Identity, identity.id) is None


def test_delete_user_keeps_an_identity_with_another_account(session, monkeypatch):
    _fake_client(monkeypatch)
    server = _server(session)
    identity, user = _identity_user(session, server, "alice")
    session.add(
        User(
            token="t-alice-plex",
            username="alice-plex",
            email="alice@example.com",
            code="INVITE0001",
            server_id=server.id,
            identity_id=identity.id,
        )
    )
    session.commit()

    service.delete_user(user.id)

    assert session.get(Identity, identity.id) is not None


def test_remove_user_from_server_deletes_the_empty_identity(session, monkeypatch):
    _fake_client(monkeypatch)
    monkeypatch.setattr(service, "send_user_lifecycle_email", lambda *a, **k: None)
    server = _server(session)
    identity, user = _identity_user(session, server, "alice")

    assert service.remove_user_from_server(user.id, server.id) is True

    assert session.get(Identity, identity.id) is None
