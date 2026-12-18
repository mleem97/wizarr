"""Guard the styling contract for markdown and widget buttons.

The docs (``docs/using-wizarr/customise-steps.md``) tell admins to add
``{.btn}`` to a markdown link to make it look like a button, and bundled
steps such as ``wizard_steps/kavita/01_intro.md`` already use it. The
``attr_list`` extension keeps the class on the rendered anchor, so the class
has to exist in the stylesheet. The project has no JavaScript test runner,
so these checks inspect the rendered HTML and the static sources instead.
"""

import re
from pathlib import Path
from types import SimpleNamespace

from app.blueprints.wizard.routes import _render
from app.services.wizard_widgets import ButtonWidget

STYLE_CSS = Path(__file__).parent.parent / "app" / "static" / "src" / "style.css"
WIZARD_STEPS_JS = (
    Path(__file__).parent.parent / "app" / "static" / "js" / "wizard-steps.js"
)


def _css() -> str:
    return STYLE_CSS.read_text(encoding="utf-8")


def _rule(selector: str, css: str) -> str:
    """Return the declaration block of the first rule with this selector."""
    match = re.search(
        rf"(?:^|\n)[^{{}}]*{re.escape(selector)}(?![\w-])[^{{}}]*\{{([^{{}}]*)\}}",
        css,
    )
    assert match, f"No CSS rule for {selector}"
    return match.group(1)


def test_markdown_btn_class_is_styled():
    declarations = _rule(".btn", _css())

    # A plain primary button, and no underline: the anchor sits inside .prose,
    # whose typography styles would otherwise render it as a plain link.
    assert "bg-primary" in declarations
    assert "no-underline" in declarations


def test_button_widget_uses_theme_primary_colors():
    defined = {"primary"} | set(
        re.findall(r"--color-(primary(?:[_-][a-z0-9]+)?)\s*:", _css())
    )
    html = ButtonWidget().render("plex", url="https://example.com", text="Open")

    used = set(re.findall(r"(?:bg|ring|text|border)-(primary(?:[-_][a-z0-9]+)?)", html))

    assert used
    assert used <= defined, (
        f"ButtonWidget uses colors that are not in the Tailwind theme: "
        f"{sorted(used - defined)}"
    )


def test_step_markdown_btn_link_keeps_class(app):
    with app.test_request_context("/"):
        output = _render(
            SimpleNamespace(
                content='[Download](https://example.com){:target="_blank" .btn}'
            ),
            {},
        )

    assert 'class="btn"' in output


def test_gated_next_button_is_reprocessed_by_htmx():
    """htmx loads deferred, so on a full page load it can process the Next
    button before the interaction gating removed ``hx-get``. After restoring
    the attribute, ``enableAllButtons`` has to call ``htmx.process`` again,
    otherwise the button stays unbound (issue #81).
    """
    js = WIZARD_STEPS_JS.read_text(encoding="utf-8")

    assert "htmx.process(next)" in js
