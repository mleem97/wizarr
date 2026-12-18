from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.services.wizard_widgets import (
    WIDGET_REGISTRY,
    ButtonWidget,
    CollectionMediaWidget,
    DownloadLinksWidget,
    detect_download_platform,
    process_widget_placeholders,
)


def test_button_widget_resolves_context_variable_url():
    html = ButtonWidget().render(
        "jellyfin",
        _context={"external_url": "https://jellyfin.example.com"},
        url="external_url",
        text="Open Jellyfin",
    )

    assert 'href="https://jellyfin.example.com"' in html
    assert "Open Jellyfin" in html


def test_button_widget_accepts_legacy_context_keyword():
    html = ButtonWidget().render(
        "jellyfin",
        context={"external_url": "https://jellyfin.example.com"},
        url="external_url",
        text="Open Jellyfin",
    )

    assert 'href="https://jellyfin.example.com"' in html


def test_process_widget_placeholders_passes_context_to_button_widget():
    html = process_widget_placeholders(
        '{{ widget:button url="external_url" text="Open Jellyfin" }}',
        "jellyfin",
        context={"external_url": "https://jellyfin.example.com"},
    )

    assert 'href="https://jellyfin.example.com"' in html
    assert "Open Jellyfin" in html


def test_collection_widget_is_registered_and_renders_plex_posters():
    first_item = SimpleNamespace(
        title="Arrival", thumbUrl="http://plex/photo/1?token=x"
    )
    second_item = SimpleNamespace(title="Dune", thumbUrl="http://plex/photo/2?token=x")
    collection = SimpleNamespace(
        title="Sci-Fi", items=lambda: [first_item, second_item]
    )
    section = SimpleNamespace(collections=lambda: [collection])
    client = SimpleNamespace(
        server=SimpleNamespace(library=SimpleNamespace(sections=lambda: [section])),
        generate_image_proxy_url=lambda url: f"/image-proxy?source={url}",
    )
    server = SimpleNamespace(server_type="plex")
    query = MagicMock()
    query.filter_by.return_value.first.return_value = server

    with (
        patch("app.models.MediaServer.query", query),
        patch("app.services.wizard_widgets.get_media_client", return_value=client),
    ):
        html = process_widget_placeholders(
            '{{ widget:collection_media collection="sci-fi" limit=1 }}', "plex"
        )

    assert "Unknown widget" not in html
    assert "Arrival" in html
    assert "Dune" not in html
    assert "/image-proxy?source=http://plex/photo/1?token=x" in html


def test_collection_widget_rejects_missing_collection_name():
    assert CollectionMediaWidget().get_data("plex") == {"items": [], "limit": 15}


def test_wizard_step_editor_offers_collection_widget():
    templates = Path(__file__).parents[1] / "app" / "templates" / "modals"
    step_form = (templates / "wizard-step-form.html").read_text(encoding="utf-8")
    # Die Widget-Auswahl liegt seit dem Template-Refactor im Include.
    template = (templates / "_wizard_widget_picker.html").read_text(encoding="utf-8")

    assert '_wizard_widget_picker.html' in step_form
    assert "insertWidget('collection_media')" in template
    assert 'widget:collection_media collection="Collection Name" limit=15' in template


def test_download_links_widget_is_registered():
    assert isinstance(WIDGET_REGISTRY["download_links"], DownloadLinksWidget)


def test_wizard_step_editor_offers_download_links_widget():
    templates = Path(__file__).parents[1] / "app" / "templates" / "modals"
    template = (templates / "_wizard_widget_picker.html").read_text(encoding="utf-8")

    assert "insertWidget('download_links')" in template
    assert 'widget:download_links android="URL"' in template


@pytest.mark.parametrize(
    ("user_agent", "expected"),
    [
        ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)", "ios"),
        ("Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X)", "ios"),
        # iPadOS reports itself as a Macintosh, but with Mobile in the string.
        ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15) Mobile/15E148", "ios"),
        ("Mozilla/5.0 (Linux; Android 14; Pixel 8)", "android"),
        ("Mozilla/5.0 (Linux; Android 9; AFTMM Build/PS7233)", "tv"),
        ("Mozilla/5.0 (Linux; Android 12; Chromecast)", "tv"),
        ("Mozilla/5.0 (Web0S; Linux/SmartTV)", "tv"),
        # A console says "Windows" too, so it must be checked before it.
        ("Mozilla/5.0 (Windows NT 10.0; Win64; x64; Xbox One)", "tv"),
        ("Roku/DVP-9.10 (519.10E04111A)", "roku"),
        ("Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "windows"),
        ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", "macos"),
        ("Mozilla/5.0 (X11; Linux x86_64)", "linux"),
        ("Werkzeug/3.0", None),
        ("", None),
    ],
)
def test_detect_download_platform(user_agent, expected):
    assert detect_download_platform(user_agent) == expected


DOWNLOAD_SOURCE = (
    '{{ widget:download_links android="https://android.example/app" '
    'ios="https://ios.example/app" windows="https://windows.example/app" }}'
)


def test_download_links_widget_puts_detected_device_first(app):
    with app.test_request_context(
        "/", headers={"User-Agent": "Mozilla/5.0 (Linux; Android 14; Pixel 8)"}
    ):
        html = process_widget_placeholders(DOWNLOAD_SOURCE, "jellyfin")

    assert "On this device? Start here" in html
    assert "Android phone or tablet" in html
    assert "Other devices" in html
    # The detected app is highlighted first; the other doors follow below.
    assert html.index("https://android.example/app") < html.index(
        "https://ios.example/app"
    )
    assert html.index("https://android.example/app") < html.index(
        "https://windows.example/app"
    )


def test_download_links_widget_lists_everything_without_detection(app):
    source = (
        '{{ widget:download_links android="https://android.example/app" '
        'web="external_url" }}'
    )
    with app.test_request_context("/", headers={"User-Agent": "Werkzeug/3.0"}):
        html = process_widget_placeholders(
            source, "jellyfin", context={"external_url": "https://media.example"}
        )

    assert "On this device? Start here" not in html
    assert "Choose your device" in html
    assert "https://android.example/app" in html
    assert "https://media.example" in html


def test_download_links_widget_skips_unsafe_urls(app):
    source = (
        '{{ widget:download_links android="javascript:alert(1)" '
        'ios="https://ios.example/app" }}'
    )
    with app.test_request_context("/", headers={"User-Agent": "Werkzeug/3.0"}):
        html = process_widget_placeholders(source, "jellyfin")

    assert "javascript" not in html
    assert "https://ios.example/app" in html


def test_download_links_widget_renders_no_links_without_parameters(app):
    with app.test_request_context("/"):
        html = process_widget_placeholders("{{ widget:download_links }}", "jellyfin")

    assert "Choose your device" not in html
    assert "<a " not in html
