"""A Jellyfin account of an LDAP invite must be managed by the LDAP plugin.

Jellyfin creates every user with the default authentication provider. The
LDAP plugin only authenticates, and changes the password of, users whose
policy names its provider: it ignores the Wizarr account otherwise, so a
password change stayed in Jellyfin and login with the e-mail address failed
(issue #10).
"""

import pytest

from app.models import Invitation, LDAPConfiguration, MediaServer, User
from app.services.media.jellyfin import JellyfinClient

LDAP_PROVIDER = "Jellyfin.Plugin.LDAP_Auth.LdapAuthenticationProviderPlugin"
DEFAULT_PROVIDER = "Jellyfin.Server.Implementations.Users.DefaultAuthenticationProvider"


class _Response:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


class _LdapJellyfin(JellyfinClient):
    """A Jellyfin client that records the policies instead of sending them."""

    def __init__(self, server=None, providers=(LDAP_PROVIDER,)):
        if server is not None:
            self._attach_server_row(server)
        self.providers = list(providers)
        self.provider_list_error = None
        self.policy_error = False
        self.policy_updates: list[dict] = []

    def create_user(self, username, password):
        return "jf-user-1"

    def _set_specific_folders(self, user_id, names):
        return None

    def get(self, path, **kwargs):
        if path == "/Auth/Providers":
            if self.provider_list_error:
                raise RuntimeError(self.provider_list_error)
            return _Response(
                [{"Name": "Default", "Id": DEFAULT_PROVIDER}]
                + [{"Name": "LDAP-Authentication", "Id": p} for p in self.providers]
            )
        return _Response({"Policy": {"IsAdministrator": False}})

    def set_policy(self, user_id, policy):
        if self.policy_error:
            raise RuntimeError("server error")
        self.policy_updates.append(policy)


@pytest.fixture
def ldap_config(session):
    """An enabled LDAP configuration. The session fixture does not remove it."""
    config = LDAPConfiguration(
        enabled=True,
        server_url="ldap://ldap.example.com",
        user_base_dn="ou=people,dc=example,dc=com",
    )
    session.add(config)
    session.commit()
    yield config
    LDAPConfiguration.query.delete()
    session.commit()


def _server(session):
    server = MediaServer(
        name="Jellyfin",
        server_type="jellyfin",
        url="http://jellyfin.local",
        api_key="key",
    )
    session.add(server)
    session.commit()
    return server


def test_the_ldap_provider_is_written_to_the_policy(session):
    client = _LdapJellyfin()

    assert client.link_ldap_authentication("jf-user-1") is True

    policy = client.policy_updates[-1]
    assert policy["AuthenticationProviderId"] == LDAP_PROVIDER
    assert policy["PasswordResetProviderId"] == LDAP_PROVIDER
    assert policy["IsAdministrator"] is False  # the other policy fields stay


def test_without_ldap_plugin_the_user_keeps_local_authentication(session):
    client = _LdapJellyfin(providers=())

    assert client.link_ldap_authentication("jf-user-1") is False
    assert client.policy_updates == []


def test_unreadable_provider_list_keeps_local_authentication(session):
    client = _LdapJellyfin()
    client.provider_list_error = "server error"

    assert client.link_ldap_authentication("jf-user-1") is False
    assert client.policy_updates == []


def test_a_failed_switch_does_not_raise(session):
    """The account exists with local auth: the caller must not fail."""
    client = _LdapJellyfin()
    client.policy_error = True

    assert client.link_ldap_authentication("jf-user-1") is False


def test_jellyfin_join_of_an_ldap_invite_links_the_ldap_provider(session, ldap_config):
    server = _server(session)
    session.add(
        Invitation(code="LDAPCODE", used=False, unlimited=True, create_ldap_user=True)
    )
    session.commit()
    client = _LdapJellyfin(server)

    ok, message = client._do_join(
        "viewer", "password123", "password123", "viewer@example.com", "LDAPCODE"
    )

    assert ok, message
    assert client.policy_updates[-1]["AuthenticationProviderId"] == LDAP_PROVIDER
    assert User.query.filter_by(username="viewer").count() == 1


def test_jellyfin_join_without_ldap_invite_keeps_local_authentication(
    session, ldap_config
):
    """LDAP is configured, but this invite does not create an LDAP user."""
    server = _server(session)
    session.add(Invitation(code="LOCALCODE", used=False, unlimited=True))
    session.commit()
    client = _LdapJellyfin(server)

    ok, message = client._do_join(
        "viewer", "password123", "password123", "viewer@example.com", "LOCALCODE"
    )

    assert ok, message
    assert all(
        "AuthenticationProviderId" not in policy for policy in client.policy_updates
    )
