"""The address that invite and password reset links start with, when the
admin reaches Wizarr at a different address from their users."""

from urllib.parse import urlsplit

from app.services.instance_url_resolver import get_configured_public_url


def parse_public_url(value: str) -> str:
    """Return *value* without its last ``/``. Raise ``ValueError`` if it isn't
    an http(s) address, or has a user name, a query or a fragment."""
    parts = urlsplit(value)
    if (
        parts.scheme not in ("http", "https")
        or not parts.netloc
        or "@" in parts.netloc
        or parts.query
        or parts.fragment
    ):
        raise ValueError(value)
    return value.rstrip("/")


def get_public_url() -> str | None:
    """The configured public address, normalized, or ``None``.

    Thin alias for the canonical lookup in ``instance_url_resolver`` so both
    modules agree on how the ``public_url`` setting is read.
    """
    return get_configured_public_url()


def public_link(path: str, fallback_base: str) -> str:
    """*path* on the public address, or on *fallback_base* if there is none."""
    return (get_configured_public_url() or fallback_base.rstrip("/")) + path
