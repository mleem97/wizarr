"""Internal admin-only label for invite codes (#61).

The label is stored on the invitation, shown in the invite table, and never
shown to the invitee.
"""

from app.models import Invitation, MediaServer

# /invite is an HTMX-only endpoint (it redirects to the dashboard otherwise).
HX = {"HX-Request": "true", "HX-Current-URL": "http://localhost/admin/invites"}


def _server(session):
    server = MediaServer(
        name="Plex", server_type="plex", url="http://plex.local", api_key="token"
    )
    session.add(server)
    session.commit()
    return server


def _create_invite(client, server, **data):
    return client.post(
        "/invite",
        data={"server_ids": str(server.id), "expires": "never", **data},
        headers=HX,
    )


def test_label_defaults_to_null(session):
    invitation = Invitation(code="NOLABEL1")
    session.add(invitation)
    session.commit()

    assert invitation.label is None


def test_create_invite_stores_trimmed_label(admin_client, session):
    server = _server(session)

    response = _create_invite(admin_client, server, label="  For Alice  ")

    assert response.status_code == 200
    assert Invitation.query.one().label == "For Alice"


def test_create_invite_without_label_stores_null(admin_client, session):
    server = _server(session)

    response = _create_invite(admin_client, server)

    assert response.status_code == 200
    assert Invitation.query.one().label is None


def test_create_invite_with_blank_label_stores_null(admin_client, session):
    server = _server(session)

    response = _create_invite(admin_client, server, label="   ")

    assert response.status_code == 200
    assert Invitation.query.one().label is None


def test_invite_table_shows_label(admin_client, session):
    invitation = Invitation(code="LABEL123", label="For Alice", unlimited=True)
    session.add(invitation)
    session.commit()

    response = admin_client.post("/invite/table", data={})

    assert response.status_code == 200
    assert b"For Alice" in response.data


def test_invite_table_hides_empty_label(admin_client, session):
    invitation = Invitation(code="NOLABEL2", unlimited=True)
    session.add(invitation)
    session.commit()

    response = admin_client.post("/invite/table", data={})

    assert response.status_code == 200
    assert b"NOLABEL2" in response.data
