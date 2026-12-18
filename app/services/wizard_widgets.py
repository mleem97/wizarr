"""
Wizard widget system for embedding dynamic content in wizard steps.

Widgets are inserted into markdown content using special syntax:
{{ widget:recently_added_media }}
{{ widget:recently_added_media limit=6 }}
{{ widget:recently_added_media libraries="Movies, TV Shows" limit=12 }}
{{ widget:collection_media collection="My Collection" }}
{{ widget:collection_media collection="My Collection" limit=15 }}
{{ widget:button url="https://example.com" text="Click Here" }}
{{ widget:download_links android="https://..." ios="https://..." }}

Cards use delimiter syntax:
|||
# Card Title
This is the card content with **markdown** support.
|||
"""

import logging
import re
from typing import Any
from urllib.parse import urlsplit

import markdown
from flask import (
    has_request_context,
    render_template,
    render_template_string,
    request,
    url_for,
)
from flask_babel import lazy_gettext as _l

from app.services.media.service import get_media_client
from app.services.wizard_api_check.config import DEFAULT_INTERVAL
from app.services.wizard_templates import render_wizard_template, wizard_context

# Exported so other modules (e.g. the wizard step editor) can detect the
# placeholder without depending on the widget registry.
API_CHECK_PLACEHOLDER_RE = re.compile(r"\{\{\s*widget:api_check\b")

WIDGET_PATTERN = re.compile(r"""\{\{\s*(widget:(?:[^}"']|"[^"]*"|'[^']*')*)\}\}""")


class WizardWidget:
    """Base class for wizard widgets."""

    def __init__(self, name: str, template: str):
        self.name = name
        self.template = template

    def render(self, server_type: str, _context: dict | None = None, **kwargs) -> str:
        """Render the widget with given parameters."""
        try:
            data = self.get_data(server_type, _context=_context, **kwargs)
            html_content = render_template_string(self.template, **data)
            # Wrap in markdown HTML block to ensure it's treated as raw HTML
            return f'\n\n<div class="widget-container">\n{html_content}\n</div>\n\n'
        except Exception:
            # Fail gracefully in wizard context
            return f'\n\n<div class="text-sm text-gray-500 italic">Widget "{self.name}" temporarily unavailable</div>\n\n'

    def get_data(self, _server_type: str, **_kwargs) -> dict[str, Any]:
        """Override this method to provide data for the widget."""
        return {}


class RecentlyAddedMediaWidget(WizardWidget):
    """Widget to show recently added media from the server."""

    def __init__(self):
        # The strip loops by holding the item list twice and sliding exactly
        # half its own width, so at the moment it resets the poster under every
        # pixel is the one that was already there. That only holds when the two
        # halves are identical in width, which is why the spacing is a right
        # margin on every item rather than a gap on the track: a flex gap is
        # drawn between items but not after the last one, so one half came out
        # a gap narrower than the other and the reset jumped. The CSS lives in
        # style.css, since step HTML is sanitised and drops <style> blocks.
        template = """
        {%- macro poster(item) -%}
        <div class="carousel-item">
            {% if item.thumb %}
            <img src="{{ item.thumb }}" alt="{{ item.title }}"
                 decoding="async"
                 class="w-full h-full object-cover rounded-lg shadow-lg hover:shadow-xl transition-shadow duration-300">
            {% else %}
            <div class="w-full h-full bg-gradient-to-br from-primary/20 to-primary/40 rounded-lg shadow-lg flex items-center justify-center">
                <svg class="w-8 h-8 text-primary" fill="currentColor" viewBox="0 0 20 20">
                    <path d="M4 3a2 2 0 00-2 2v10a2 2 0 002 2h12a2 2 0 002-2V5a2 2 0 00-2-2H4zm12 12H4l4-8 3 6 2-4 3 6z"/>
                </svg>
            </div>
            {% endif %}
        </div>
        {%- endmacro -%}
        {# not-prose: the widget is injected into markdown that renders inside
           .prose, whose img rule adds a ~2em vertical margin. That was harmless
           while the poster sized itself, but the item needs a fixed height for
           the two halves to match, and the margin pushed the poster down until
           the strip clipped its bottom. #}
        <div class="media-carousel-widget not-prose my-6">
            {% if items %}
            {# Every copy is 40 posters, repeating a short list and trimming the
               last repeat, so the fixed duration in style.css is always 3s per
               poster and one copy (5600px) is always wider than the strip. The
               sanitiser drops an inline animation-duration, so the length is
               what we control. Lists longer than 40 are kept whole. #}
            {% set per_copy = 40 %}
            {% if items|length < per_copy %}
            {% set run = (items * ((per_copy / items|length)|round(0, 'ceil')|int))[:per_copy] %}
            {% else %}
            {% set run = items %}
            {% endif %}
            <div class="carousel-container">
                <div class="carousel-track animate-scroll">
                    {% for item in run %}{{ poster(item) }}{% endfor %}
                    {# Second copy is what makes the reset invisible. #}
                    {% for item in run %}{{ poster(item) }}{% endfor %}
                </div>
            </div>

            {% else %}
            <div class="text-center py-8 text-gray-500 dark:text-gray-400">
                <svg class="w-12 h-12 mx-auto mb-2 text-gray-300" fill="currentColor" viewBox="0 0 20 20">
                    <path d="M4 3a2 2 0 00-2 2v10a2 2 0 002 2h12a2 2 0 002-2V5a2 2 0 00-2-2H4zm12 12H4l4-8 3 6 2-4 3 6z"/>
                </svg>
                <p class="text-sm">{{ _("No recent content available") }}</p>
            </div>
            {% endif %}
        </div>
        """
        super().__init__("recently_added_media", template)

    def get_data(self, _server_type: str, **_kwargs) -> dict[str, Any]:
        """Fetch recently added media from the server."""
        server_type = _server_type
        limit = _kwargs.get("limit", 6)

        try:
            # Get media client for the server type
            from app.models import MediaServer

            server = MediaServer.query.filter_by(server_type=server_type).first()

            if not server:
                # Try to get any server if none match the exact type
                server = MediaServer.query.first()

            if not server:
                return {"items": [], "limit": limit}

            client = get_media_client(server.server_type, server)

            if not client:
                return {"items": [], "limit": limit}

            library_names = widget_library_names(server, _kwargs.get("libraries"))
            recent_items = client.get_recent_items(
                limit=limit, library_names=library_names
            )

            return {"items": recent_items, "limit": limit}

        except Exception:
            # Return empty data on any error to fail gracefully
            return {"items": [], "limit": limit}


def widget_library_names(server, requested: object = None) -> set[str] | None:
    """Return the names of the libraries that a media widget can show.

    ``requested`` is the ``libraries`` argument: names with commas between
    them. Without it, the widget uses the libraries that are enabled in
    Wizarr for the server. ``None`` means that Wizarr has no library list for
    the server, so the widget can show all libraries.
    """
    if requested is not None and str(requested).strip():
        return {name.strip() for name in str(requested).split(",") if name.strip()}

    from app.models import Library

    libraries = Library.query.filter_by(server_id=server.id).all()
    if not libraries:
        return None
    return {library.name for library in libraries if library.enabled}


class CollectionMediaWidget(RecentlyAddedMediaWidget):
    """Show posters from a named Plex collection."""

    def __init__(self):
        # Reuse Wizarr's built-in carousel so upstream styling changes continue
        # to apply to this custom widget.
        super().__init__()
        self.name = "collection_media"

    def get_data(self, _server_type: str, **_kwargs) -> dict[str, Any]:
        collection_name = str(_kwargs.get("collection", "")).strip()
        try:
            limit = max(0, int(_kwargs.get("limit", 15)))
        except (TypeError, ValueError):
            limit = 15

        if not collection_name:
            return {"items": [], "limit": limit}

        try:
            from app.models import MediaServer

            server = MediaServer.query.filter_by(server_type=_server_type).first()
            if server is None:
                return {"items": [], "limit": limit}

            client = get_media_client(server.server_type, server)
            plex = getattr(client, "server", None)
            if plex is None or not hasattr(plex, "library"):
                return {"items": [], "limit": limit}

            wanted = collection_name.casefold()
            for section in plex.library.sections():
                for collection in section.collections():
                    if str(collection.title).casefold() != wanted:
                        continue

                    media_items = collection.items()
                    if limit:
                        media_items = media_items[:limit]

                    return {
                        "items": [
                            self._normalise_item(item, client) for item in media_items
                        ],
                        "limit": limit,
                    }
        except Exception as exc:
            logging.warning(
                "Unable to render Plex collection %r: %s", collection_name, exc
            )

        return {"items": [], "limit": limit}

    @staticmethod
    def _normalise_item(item, client) -> dict[str, str]:
        title = str(getattr(item, "title", ""))
        thumb_url = ""

        try:
            # PlexAPI's thumbUrl is already an absolute, authenticated URL.
            direct_url = getattr(item, "thumbUrl", "") or ""
            if direct_url:
                thumb_url = client.generate_image_proxy_url(direct_url)
        except Exception as exc:
            logging.debug("Failed to proxy artwork for %r: %s", title, exc)

        return {"title": title, "thumb": thumb_url}


class CardWidget(WizardWidget):
    """Widget to create a card - not used with standard widget syntax, rendered via delimiter."""

    def __init__(self):
        # Placeholder - cards are handled by process_card_delimiters
        super().__init__("card", "")

    def render(self, server_type: str, _context: dict | None = None, **kwargs) -> str:  # noqa: ARG002
        """Cards should use delimiter syntax instead."""
        return '\n\n<div class="text-sm text-yellow-500 italic">Use ||| delimiter syntax for cards instead</div>\n\n'


def resolve_widget_url(url: str, context: dict) -> str:
    """Resolve and validate a widget's URL parameter.

    The value may be a literal URL, a wizard template such as
    ``{{ external_url }}/web``, or the bare name of a context value. Returns
    an empty string when the URL is missing or has an unsafe scheme.
    """
    url = str(url or "")

    if "{{" in url or "{%" in url:
        url = render_wizard_template(url, context)
    elif url and not url.startswith(("http://", "https://", "//")) and "/" not in url:
        if url in context:
            url = context[url]
        else:
            try:
                url = render_wizard_template(f"{{{{ {url} }}}}", context)
            except Exception as exc:
                logging.debug("Failed to render URL template '%s': %s", url, exc)

    url = str(url or "")
    # Reject executable URL schemes and control characters.
    if any(ord(char) < 32 for char in url) or urlsplit(url).scheme.lower() not in (
        "",
        "http",
        "https",
        "mailto",
    ):
        return ""

    if (
        url
        and not urlsplit(url).scheme
        and not url.startswith(("/", "#"))
        and "." in url
    ):
        # If it looks like a domain, prepend https://
        url = f"https://{url}"

    return url


class ButtonWidget(WizardWidget):
    """Widget to create a standard Wizarr button with a link."""

    def __init__(self):
        # Empty template since we'll override render
        super().__init__("button", "")

    def render(self, server_type: str, _context: dict | None = None, **kwargs) -> str:  # noqa: ARG002
        """Render the button widget with direct HTML generation."""
        try:
            import html

            text = str(kwargs.get("text", "Click Here"))
            context = wizard_context(_context or kwargs.pop("context", {}) or {})
            url = resolve_widget_url(str(kwargs.get("url", "")), context)

            if text.startswith("_("):
                text = render_wizard_template(f"{{{{ {text} }}}}", context)
            elif "{{" in text or "{%" in text:
                text = render_wizard_template(text, context)

            # Validate required parameters after processing
            if not url:
                # Empty URL means server not configured - hide button gracefully
                return ""

            if not text:
                return '\n\n<div class="text-sm text-red-500 italic">Button widget requires text parameter</div>\n\n'

            # Escape for safety
            escaped_text = html.escape(text)
            escaped_url = html.escape(url)

            # Generate button HTML
            return f'''
<div class="flex justify-center w-full my-6">
<div class="inline-flex">
    <a href="{escaped_url}" class="inline-flex items-center px-6 py-3 text-base font-medium text-white bg-primary rounded-lg hover:bg-primary-hover focus:ring-4 focus:ring-primary-300 dark:bg-primary-600 dark:hover:bg-primary dark:focus:ring-primary-800 transition-colors duration-200" style="text-decoration: none;" target="_blank" rel="noopener noreferrer">
        {escaped_text}
    </a>
</div>
</div>
'''

        except Exception:
            logging.debug("Cannot render wizard button.", exc_info=True)
            return '\n\n<div class="text-sm text-gray-500 italic">Button unavailable</div>\n\n'


# App download platforms that the download_links widget knows, in the order
# of the plain list under the highlighted device. lazy_gettext keeps the
# labels translatable without needing an application context at import time.
DOWNLOAD_PLATFORMS = {
    "android": _l("Android phone or tablet"),
    "ios": _l("iPhone or iPad"),
    "windows": _l("Windows PC"),
    "macos": _l("Mac"),
    "linux": _l("Linux"),
    "tv": _l("Smart TV or streaming device"),
    "roku": _l("Roku"),
    "web": _l("Web browser"),
}

# Devices that are not simply "Android" or "Linux": a Fire TV says both, and a
# smart TV often says only Linux. Checked before the plain platform names.
_TV_USER_AGENT = re.compile(
    r"smart-?tv|smarttv|hbbtv|tizen|web0s|webos|bravia|appletv|apple ?tv|"
    r"fire ?tv|\baft\w|android tv|googletv|chromecast|crkey|xbox|playstation",
    re.IGNORECASE,
)


def detect_download_platform(user_agent: str | None = None) -> str | None:
    """Return the download platform key for a User-Agent, or None.

    Without ``user_agent`` the User-Agent of the current request is read, so
    the wizard page detects the device that just arrived. The order of the
    checks matters: an iPad says "Macintosh", and a Fire TV says both
    "Android" and "Linux", so the specific devices must come first.
    """
    if user_agent is None:
        if not has_request_context():
            return None
        user_agent = request.headers.get("User-Agent", "")

    ua = user_agent.lower()
    if not ua:
        return None
    if "roku" in ua:
        return "roku"
    if "iphone" in ua or "ipad" in ua or "ipod" in ua:
        return "ios"
    if "macintosh" in ua and "mobile" in ua:  # iPadOS reports itself as a Mac
        return "ios"
    if _TV_USER_AGENT.search(ua):
        return "tv"
    if "android" in ua:
        return "android"
    if "windows" in ua:
        return "windows"
    if "macintosh" in ua or "mac os x" in ua:
        return "macos"
    if "linux" in ua or "x11" in ua:
        return "linux"
    return None


class DownloadLinksWidget(WizardWidget):
    """Show app download links with the visitor's device first.

    The platform links are parameters, so the same widget works for every
    media server::

        {{ widget:download_links android="https://..." ios="https://..."
           windows="https://..." web="external_url" }}

    The widget reads the browser's User-Agent and puts the matching link in a
    highlighted card at the top. Every other link stays in a plain list below,
    so a wrong guess costs nothing.
    """

    def __init__(self):
        template = """
        <div class="download-links-widget not-prose my-6 space-y-4">
          {% if detected %}
          <div class="rounded-xl border-2 border-primary/40 bg-primary/5 dark:bg-primary/10 p-5 sm:p-6">
            <p class="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-primary">
              <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 18h.01M8 21h8a2 2 0 002-2V5a2 2 0 00-2-2H8a2 2 0 00-2 2v14a2 2 0 002 2z"></path>
              </svg>
              {{ _("On this device? Start here") }}
            </p>
            <p class="mt-3 text-lg font-semibold text-gray-900 dark:text-white">{{ detected.label }}</p>
            <a href="{{ detected.url|e }}" target="_blank" rel="noopener noreferrer"
               class="mt-4 inline-flex w-full sm:w-auto items-center justify-center px-6 py-3 text-base font-medium text-white bg-primary rounded-lg hover:bg-primary-hover transition-colors duration-200 no-underline">
              {{ _("Download") }}
            </a>
          </div>
          {% endif %}
          {% if links %}
          <div class="rounded-xl border border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-800 p-5 sm:p-6">
            <p class="text-xs font-semibold uppercase tracking-wider text-gray-500 dark:text-gray-400">
              {% if detected %}{{ _("Other devices") }}{% else %}{{ _("Choose your device") }}{% endif %}
            </p>
            <ul class="mt-2 divide-y divide-gray-200 dark:divide-gray-700">
              {% for link in links %}
              <li>
                <a href="{{ link.url|e }}" target="_blank" rel="noopener noreferrer"
                   class="flex items-center justify-between gap-3 py-3 text-sm font-medium text-gray-700 dark:text-gray-200 hover:text-primary dark:hover:text-primary no-underline">
                  <span>{{ link.label }}</span>
                  <span aria-hidden="true" class="text-primary">&rarr;</span>
                </a>
              </li>
              {% endfor %}
            </ul>
          </div>
          {% endif %}
        </div>
        """
        super().__init__("download_links", template)

    def get_data(
        self, _server_type: str, _context: dict | None = None, **_kwargs
    ) -> dict[str, Any]:
        context = wizard_context(_context or {})

        links = []
        for key, label in DOWNLOAD_PLATFORMS.items():
            raw = _kwargs.get(key)
            if raw is None or not str(raw).strip():
                continue
            url = resolve_widget_url(str(raw), context)
            if url:
                links.append({"key": key, "label": label, "url": url})

        detected_key = detect_download_platform()
        detected = next((link for link in links if link["key"] == detected_key), None)
        if detected is not None:
            links.remove(detected)

        return {"detected": detected, "links": links}


def _neutralize_jinja(html: str) -> str:
    """Strip every brace from rendered widget HTML.

    ``_render`` re-parses widget output as a Jinja template with autoescape
    off, so any ``{{``/``{%`` that survives here would execute against that
    template's context (e.g. leaking ``config.SECRET_KEY``). ``html.escape``
    does not touch braces, so this is what actually neutralises admin-authored
    text - applied after render_template, it also catches braces the config
    layer's own filter might miss (e.g. lone ``{``/``}``).
    """
    return html.replace("{", "&#123;").replace("}", "&#125;")


class ApiCheckWidget(WizardWidget):
    """Widget for the wizard API-check gate's status card."""

    def __init__(self):
        # Empty template since we'll override render
        super().__init__("api_check", "")

    def render(self, server_type: str, _context: dict | None = None, **kwargs) -> str:  # noqa: ARG002
        """Render the gate's status card, ignoring every markdown parameter.

        Params on the placeholder must not be able to redirect the check or
        change its timing, so only ``_context`` (server-derived) is trusted.
        """
        try:
            context = _context or {}
            step_id = context.get("wizard_step_id")
            view = context.get("wizard_api_check")
            if (
                step_id is None
                or not isinstance(view, dict)
                or not view.get("is_active")
            ):
                return ""

            passed = bool(context.get("wizard_gate_passed"))
            interval = view.get("interval_seconds") or DEFAULT_INTERVAL

            html_content = render_template(
                "wizard/_api_check_card.html",
                step_id=step_id,
                state="passed" if passed else "pending",
                message=view.get("success_message")
                if passed
                else view.get("pending_message"),
                interval=interval,
                retry_after=0,
                check_url=url_for("wizard.api_check", step_id=step_id),
                show_button=not passed,
                trigger="" if passed else f"load, every {interval}s",
            )
            html_content = _neutralize_jinja(html_content)
            return f'\n\n<div class="widget-container">\n{html_content}\n</div>\n\n'
        except Exception:
            # Fail gracefully in wizard context
            return f'\n\n<div class="text-sm text-gray-500 italic">Widget "{self.name}" temporarily unavailable</div>\n\n'


# Widget registry
WIDGET_REGISTRY = {
    "recently_added_media": RecentlyAddedMediaWidget(),
    "collection_media": CollectionMediaWidget(),
    "button": ButtonWidget(),
    "download_links": DownloadLinksWidget(),
    "api_check": ApiCheckWidget(),
}


def process_card_delimiters(content: str) -> str:
    """
    Process card delimiters (|||) and convert to styled cards.

    Example:
    |||
    # Card Title
    This is content
    |||
    """

    def replace_card(match):
        card_content = match.group(1).strip()

        if not card_content:
            return '<div class="text-sm text-red-500 italic">Empty card content</div>'

        try:
            # Convert markdown to HTML
            html_content = markdown.markdown(
                card_content, extensions=["extra", "nl2br"]
            )

            # Wrap in card styling with extra bottom margin for spacing between cards
            return f"""<div class="card-widget my-6 mb-8 rounded-xl border border-gray-200 dark:border-gray-600 bg-gray-50 dark:bg-gray-800 p-5 sm:p-6">
    <div class="prose prose-sm dark:prose-invert max-w-none">
        {html_content}
    </div>
</div>"""

        except Exception as e:
            return f'<div class="text-sm text-red-500 italic">Card rendering error: {e}</div>'

    # Match ||| ... ||| patterns
    pattern = r"\|\|\|\s*\n(.*?)\n\s*\|\|\|"
    return re.sub(pattern, replace_card, content, flags=re.DOTALL)


def process_widget_placeholders(
    content: str, server_type: str, context: dict | None = None
) -> str:
    """
    Process widget placeholders in markdown content.

    Supports syntax like:
    {{ widget:recently_added_media }}
    {{ widget:recently_added_media limit=6 }}
    {{ widget:recently_added_media libraries="Movies, TV Shows" limit=12 }}
    {{ widget:collection_media collection="My Collection" }}
    {{ widget:collection_media collection="My Collection" limit=15 }}
    {{ widget:button url="https://example.com" text="Click Here" }}
    """
    context = context or {}

    def replace_widget(match):
        full_match = match.group(0)
        widget_call = match.group(1).strip()

        # Parse widget call
        if not widget_call.startswith("widget:"):
            return full_match

        # Remove 'widget:' prefix
        widget_spec = widget_call[7:]  # len('widget:') = 7

        # Split on first space to separate widget name from parameters
        parts = widget_spec.split(None, 1)
        widget_name = parts[0]

        # Parse parameters if present
        params = {}
        if len(parts) > 1:
            param_string = parts[1]

            # Match key="value" or key=_("value") or key=value patterns
            # This regex handles:
            # 1. Quoted values: key="value with spaces"
            # 2. Function calls with quoted args: key=_("translated text")
            # 3. Unquoted values: key=123
            param_pattern = r'(\w+)=(?:"([^"]*)"|(\w+\([^)]+\))|(\S+))'

            for param_match in re.finditer(param_pattern, param_string):
                key = param_match.group(1)
                # Use quoted value if present, otherwise function call, otherwise unquoted value
                value = (
                    param_match.group(2)
                    if param_match.group(2) is not None
                    else param_match.group(3)
                    if param_match.group(3) is not None
                    else param_match.group(4)
                )

                # Try to convert to int if possible
                from contextlib import suppress

                with suppress(ValueError):
                    value = int(value)

                params[key] = value

        # Get widget and render
        widget = WIDGET_REGISTRY.get(widget_name)
        if widget:
            return widget.render(server_type, _context=context, **params)
        return f'<div class="text-sm text-red-500">Unknown widget: {widget_name}</div>'

    # Match {{ widget:... }} patterns specifically (not other {{ }} expressions)
    return WIDGET_PATTERN.sub(replace_widget, content)
