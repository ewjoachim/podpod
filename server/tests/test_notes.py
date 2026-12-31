import pytest
from podpod.feeds import notes

LINK = '<a href="{0}" target="_blank" rel="noopener noreferrer">'


@pytest.mark.parametrize(
    ("description", "expected"),
    [
        ("One\nTwo", "One<br>Two"),
        ("<p>One\nTwo</p>", "<p>One\nTwo</p>"),
        ("Tom &amp; Jerry, a < b", "Tom &amp; Jerry, a &lt; b"),
        ('<h1 class="x">Hi</h1><div style="color:red">there</div>', "<h4>Hi</h4><p>there</p>"),
        ('<p>a<img src="http://t.test/p.gif">b</p>', "<p>ab</p>"),
        ("<p onclick='x()'>a<script>alert(1)</script></p>", "<p>a</p>"),
        ('<a href="http://a.test/?x=1&amp;y=2">a</a>', LINK.format("http://a.test/?x=1&amp;y=2") + "a</a>"),
        ('<a href="javascript:x()">a</a>', "a"),
        ("See http://a.test/b.", "See " + LINK.format("http://a.test/b") + "http://a.test/b</a>."),
        (
            '<a href="http://a.test">http://a.test</a>',
            LINK.format("http://a.test") + "http://a.test</a>",
        ),
        (
            '<a href="http://a.test/&quot;><b>">x</a>',
            LINK.format("http://a.test/&quot;&gt;&lt;b&gt;") + "x</a>",
        ),
        ("&lt;script&gt;x&lt;/script&gt;", "&lt;script&gt;x&lt;/script&gt;"),
    ],
)
def test_to_html(description: str, expected: str) -> None:
    assert notes.to_html(description) == expected


def test_excerpt() -> None:
    assert notes.excerpt("<p>One &amp; two</p>\n<p>three</p><script>no</script>") == "One & two three"
    assert notes.excerpt("word " * 100, length=9) == "word word"
