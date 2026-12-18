"""The post-invite wizard repeats the username of the accounts an invitation made.

Jellyfin and Emby only accept the username at login, not the email address, and
the Plex account name is assigned by Plex. After the accounts exist, the invitee
must be able to read the name again - the password step is the only place it was
shown before.
"""

from app.models import Invitation, MediaServer, User, WizardStep


def _server(session, server_type: str) -> MediaServer:
    server = MediaServer(
        name=server_type.title(),
        server_type=server_type,
        url=f"http://{server_type}.local",
        api_key=f"{server_type}-key",
    )
    session.add(server)
    session.commit()
    return server


def _account(session, invitation: Invitation, server: MediaServer, username: str):
    session.add(
        User(
            username=username,
            email=f"{username}@example.com",
            token=f"{server.server_type}-token",
            code=invitation.code,
            server_id=server.id,
        )
    )
    session.commit()


def _step(session, server_type: str, position: int, markdown: str = "# Welcome"):
    session.add(
        WizardStep(
            server_type=server_type,
            category="post_invite",
            position=position,
            markdown=markdown,
        )
    )
    session.commit()


def _grant_wizard_access(client, code: str) -> None:
    with client.session_transaction() as sess:
        sess["wizard_access"] = code


def test_last_post_wizard_step_shows_the_login_username(client, session):
    jellyfin = _server(session, "jellyfin")
    invitation = Invitation(code="CRED01", unlimited=True)
    invitation.servers.append(jellyfin)
    session.add(invitation)
    session.commit()
    _account(session, invitation, jellyfin, "joey")
    _step(session, "jellyfin", 0)
    _grant_wizard_access(client, "CRED01")

    response = client.get("/wizard/post-wizard/0")

    assert response.status_code == 200
    assert b"Your login details" in response.data
    assert b"Jellyfin" in response.data
    assert b"joey" in response.data


def test_login_username_is_not_repeated_on_every_step(client, session):
    jellyfin = _server(session, "jellyfin")
    invitation = Invitation(code="CRED02", unlimited=True)
    invitation.servers.append(jellyfin)
    session.add(invitation)
    session.commit()
    _account(session, invitation, jellyfin, "joey")
    _step(session, "jellyfin", 0)
    _step(session, "jellyfin", 1)
    _grant_wizard_access(client, "CRED02")

    first = client.get("/wizard/post-wizard/0")
    last = client.get("/wizard/post-wizard/1")

    assert b"Your login details" not in first.data
    assert b"Your login details" in last.data


def test_combo_wizard_shows_the_username_of_the_other_server(client, session):
    plex = _server(session, "plex")
    jellyfin = _server(session, "jellyfin")
    invitation = Invitation(code="CRED03", unlimited=True)
    invitation.servers.extend([plex, jellyfin])
    session.add(invitation)
    session.commit()
    _account(session, invitation, plex, "plexh104")
    _account(session, invitation, jellyfin, "joey")
    _step(session, "jellyfin", 0)
    _grant_wizard_access(client, "CRED03")

    start = client.get("/wizard/post-wizard")
    assert start.status_code == 302
    # A high index is clamped to the last step of the combined list.
    combo = client.get(start.headers["Location"] + "/999")

    assert combo.status_code == 200
    assert b"joey" in combo.data
    # The Plex name is assigned by Plex and is not a login for Jellyfin.
    assert b"plexh104" not in combo.data


def test_wizard_step_template_can_use_the_username(client, session):
    jellyfin = _server(session, "jellyfin")
    invitation = Invitation(code="CRED04", unlimited=True)
    invitation.servers.append(jellyfin)
    session.add(invitation)
    session.commit()
    _account(session, invitation, jellyfin, "joey")
    _step(session, "jellyfin", 0, markdown="Sign in as {{ username }}.")
    _grant_wizard_access(client, "CRED04")

    response = client.get("/wizard/post-wizard/0")

    assert b"Sign in as joey." in response.data
