"""Markdown das notas da ficha, já sanitizado para HTML."""

from __future__ import annotations

import re

import markdown
import nh3
from markupsafe import Markup

_HEADING = re.compile(r"</?h[12]\b[^>]*>", re.I)
_CLEAN = nh3.Cleaner(
    tags={"p", "br", "strong", "em", "ul", "ol", "li", "h3", "h4", "a", "blockquote", "code", "pre", "hr"},
    attributes={"a": {"href", "title"}},
    url_schemes={"http", "https", "mailto"},
    link_rel="noopener noreferrer",
)


def _demote_headings(html: str) -> str:
    def replace(match: re.Match[str]) -> str:
        tag = match.group(0)
        closing = tag.startswith("</")
        return "</h3>" if closing else "<h3>"

    return _HEADING.sub(replace, html)


def render_notes(value: str | None) -> Markup:
    text = str(value or "").strip()
    if not text:
        return Markup("")
    html = markdown.markdown(text, extensions=["nl2br", "sane_lists", "fenced_code"])
    return Markup(_CLEAN.clean(_demote_headings(html)))
