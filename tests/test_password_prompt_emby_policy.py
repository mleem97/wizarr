"""The password prompt /j/<code>/password gives a new Emby user a safe policy.

The policy turns off admin rights and the features that the server and the
invitation do not allow.
"""

from unittest.mock import patch

from app.blueprints.public.routes import PLEX_JOIN_SESSION_KEY
from app.models import Invitation, MediaServer, User


class _Response:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


class PolicyCapturingClient:
    def __init__(self):
        self.user_id = "emby-user-1"
        self.policy_updates = []
        self.emby_connect_links = []

    def create_user(self, username, password):
        return self.user_id

    def get(self, endpoint):
        assert endpoint == f"/Users/{self.user_id}"
        return _Response(
            {
                "Policy": {
                    "IsAdministrator": True,
                    "EnableContentDeletion": True,
                    "EnableContentDownloading": True,
                    "EnableLiveTvAccess": True,
                    "EnableLiveTvManagement": True,
                    "AllowCameraUpload": True,
                    "EnablePublicSharing": True,
                    "AllowSharingPersonalItems": True,
                    "EnableSubtitleManagement": True,
                    "EnableRemoteControlOfOtherUsers": True,
                }
            }
        )

    def set_policy(self, user_id, policy):
        assert user_id == self.user_id
        self.policy_updates.append(policy)

    def link_emby_connect_user(self, user_id, email):
        self.emby_connect_links.append((user_id, email))


def test_password_prompt_applies_safe_emby_policy(client, session):
    plex = MediaServer(
        name="Plex", server_type="plex", url="http://plex.local", api_key="plex-key"
    )
    server = MediaServer(
        name="Emby",
        server_type="emby",
        url="http://emby.local",
        api_key="emby-key",
        allow_downloads=False,
        allow_live_tv=False,
        allow_mobile_uploads=False,
    )
    invitation = Invitation(
        code="EMBYPOLICY",
        used=False,
        unlimited=True,
        allow_downloads=False,
        allow_live_tv=False,
        allow_mobile_uploads=False,
    )
    invitation.servers = [plex, server]
    session.add_all([plex, server, invitation])
    session.commit()

    # The Plex step of the invite created this user in this browser session.
    plex_user = User(
        token="plex-user-token",
        username="viewer",
        email="viewer@example.com",
        code="EMBYPOLICY",
        server_id=plex.id,
    )
    session.add(plex_user)
    session.commit()
    with client.session_transaction() as sess:
        sess[PLEX_JOIN_SESSION_KEY] = {
            "code": "EMBYPOLICY",
            "user_id": plex_user.id,
            "username": "viewer",
            "email": "viewer@example.com",
        }

    media_client = PolicyCapturingClient()

    with patch(
        "app.services.media.service.get_client_for_media_server",
        return_value=media_client,
    ):
        response = client.post(
            "/j/EMBYPOLICY/password",
            data={
                "username": "viewer",
                "email": "viewer@example.com",
                "password": "Password123",
                "confirm": "Password123",
            },
        )

    assert response.status_code == 302
    assert len(media_client.policy_updates) == 1
    policy = media_client.policy_updates[0]
    assert policy["IsAdministrator"] is False
    assert policy["EnableContentDeletion"] is False
    assert policy["EnableContentDownloading"] is False
    assert policy["EnableLiveTvAccess"] is False
    assert policy["EnableLiveTvManagement"] is False
    assert policy["AllowCameraUpload"] is False
    assert policy["EnablePublicSharing"] is False
    assert policy["AllowSharingPersonalItems"] is False
    assert policy["EnableSubtitleManagement"] is False
    assert policy["EnableRemoteControlOfOtherUsers"] is False


def test_password_prompt_emby_connect_onboarding_uses_email_only(client, session):
    plex = MediaServer(
        name="Plex", server_type="plex", url="http://plex.local", api_key="plex-key"
    )
    server = MediaServer(
        name="Emby",
        server_type="emby",
        url="http://emby.local",
        api_key="emby-key",
        emby_connect_onboarding=True,
        allow_downloads=False,
        allow_live_tv=False,
        allow_mobile_uploads=False,
    )
    invitation = Invitation(
        code="EMBYCONN",
        used=False,
        unlimited=True,
        allow_downloads=False,
        allow_live_tv=False,
        allow_mobile_uploads=False,
    )
    invitation.servers = [plex, server]
    session.add_all([plex, server, invitation])
    session.commit()

    # The Plex step of the invite created this user in this browser session.
    plex_user = User(
        token="plex-user-token",
        username="viewer",
        email="viewer@example.com",
        code="EMBYCONN",
        server_id=plex.id,
    )
    session.add(plex_user)
    session.commit()
    with client.session_transaction() as sess:
        sess[PLEX_JOIN_SESSION_KEY] = {
            "code": "EMBYCONN",
            "user_id": plex_user.id,
            "username": "viewer",
            "email": "viewer@example.com",
        }

    get_response = client.get("/j/EMBYCONN/password")
    assert get_response.status_code == 200
    assert b'name="email"' in get_response.data
    assert b'name="password"' not in get_response.data
    assert b'name="confirm"' not in get_response.data

    media_client = PolicyCapturingClient()

    with patch(
        "app.services.media.service.get_client_for_media_server",
        return_value=media_client,
    ):
        response = client.post(
            "/j/EMBYCONN/password",
            data={"email": "Viewer@Example.COM"},
        )

    assert response.status_code == 302
    assert media_client.emby_connect_links == [("emby-user-1", "viewer@example.com")]
