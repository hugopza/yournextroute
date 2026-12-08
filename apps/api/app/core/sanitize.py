"""HTML sanitising for untrusted third-party content (job descriptions).

Uses ``nh3`` (MIT; Python bindings for the Rust ``ammonia`` crate) with a
strict allowlist: basic formatting and lists, links forced to
``rel="noopener noreferrer nofollow"``, no images, no styles, no scripts, no
event handlers, no ``javascript:`` URLs. Raw HTML is stored as received but is
never returned by the API; only the output of :func:`sanitize_html` is.
"""

import nh3

ALLOWED_TAGS = frozenset(
    {
        "a",
        "b",
        "blockquote",
        "br",
        "code",
        "div",
        "em",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "hr",
        "i",
        "li",
        "ol",
        "p",
        "pre",
        "span",
        "strong",
        "table",
        "tbody",
        "td",
        "th",
        "thead",
        "tr",
        "u",
        "ul",
    }
)
ALLOWED_ATTRIBUTES: dict[str, set[str]] = {"a": {"href", "title"}}
URL_SCHEMES = frozenset({"http", "https", "mailto"})
MAX_INPUT_CHARS = 500_000


def sanitize_html(html: str | None) -> str | None:
    """Return allowlisted HTML, or ``None`` when nothing safe remains."""
    if html is None:
        return None
    cleaned = nh3.clean(
        html[:MAX_INPUT_CHARS],
        tags=set(ALLOWED_TAGS),
        clean_content_tags={"script", "style", "template", "noscript", "iframe"},
        attributes=ALLOWED_ATTRIBUTES,
        url_schemes=set(URL_SCHEMES),
        link_rel="noopener noreferrer nofollow",
        strip_comments=True,
    ).strip()
    return cleaned or None
