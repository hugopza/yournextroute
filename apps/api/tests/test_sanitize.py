import pytest

from app.core.sanitize import sanitize_html


@pytest.mark.parametrize(
    "dirty",
    [
        "<script>alert(1)</script>",
        '<p onclick="alert(1)">x</p>',
        '<a href="javascript:alert(1)">x</a>',
        '<img src="x" onerror="alert(1)">',
        '<iframe src="https://evil.example"></iframe>',
        "<style>body{display:none}</style>",
        "<svg><script>alert(1)</script></svg>",
        '<a href="data:text/html;base64,PHNjcmlwdD4=">x</a>',
        "<!-- <script>alert(1)</script> -->",
        '<form action="https://evil.example"><input name="q"></form>',
    ],
)
def test_dangerous_markup_is_removed(dirty: str) -> None:
    clean = sanitize_html(dirty) or ""
    lowered = clean.lower()
    for needle in (
        "<script",
        "alert",
        "onclick",
        "onerror",
        "javascript:",
        "<iframe",
        "<style",
        "<img",
        "data:",
        "<form",
        "<input",
        "<svg",
    ):
        assert needle not in lowered, (dirty, clean)


def test_formatting_and_safe_links_survive() -> None:
    clean = sanitize_html(
        "<h2>Role</h2><ul><li><strong>Python</strong></li></ul>"
        '<a href="https://jobs.example/1" target="_blank">Apply</a>'
    )
    assert clean is not None
    assert "<h2>Role</h2>" in clean
    assert "<li><strong>Python</strong></li>" in clean
    assert 'href="https://jobs.example/1"' in clean
    assert 'rel="noopener noreferrer nofollow"' in clean
    assert "target" not in clean


def test_empty_results_are_none() -> None:
    assert sanitize_html(None) is None
    assert sanitize_html("<script>x</script>") is None
