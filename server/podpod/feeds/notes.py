"""Episode descriptions, as HTML that is safe to show."""

import html
import html.parser
import re

_TAGS = {t: t for t in ("p", "br", "ul", "ol", "li", "b", "strong", "i", "em", "blockquote")} | {
    "div": "p",
    **{f"h{n}": "h4" for n in range(1, 7)},
}
_HIDDEN = {"script", "style"}
_HAS_LAYOUT = re.compile(r"<(?:p|br|div|li)\b", re.IGNORECASE)
_TAG = re.compile(r"<[^>]*>")
_URL = re.compile(r"(https?://[^\s<>\"]*[^\s<>\".,;:!?)\]'»])")


def _link(url: str) -> str:
    return f'<a href="{html.escape(url)}" target="_blank" rel="noopener noreferrer">'


class _Writer(html.parser.HTMLParser):
    """Writes the text and the known tags again, without their attributes. The rest is left out."""

    def __init__(self) -> None:
        super().__init__()
        self.out: list[str] = []
        self.in_link = False
        self.hidden = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _TAGS:
            self.out.append(f"<{_TAGS[tag]}>")
        elif tag in _HIDDEN:
            self.hidden = True
        elif tag == "a" and not self.in_link:
            url = (dict(attrs).get("href") or "").strip()
            if url.lower().startswith(("http://", "https://", "mailto:")):
                self.out.append(_link(url))
                self.in_link = True

    def handle_endtag(self, tag: str) -> None:
        if tag in _TAGS and tag != "br":
            self.out.append(f"</{_TAGS[tag]}>")
        elif tag in _HIDDEN:
            self.hidden = False
        elif tag == "a" and self.in_link:
            self.out.append("</a>")
            self.in_link = False

    def handle_data(self, data: str) -> None:
        if self.hidden:
            return
        for i, text in enumerate([data] if self.in_link else _URL.split(data)):
            is_url = i % 2 == 1
            self.out.append(f"{_link(text)}{html.escape(text)}</a>" if is_url else html.escape(text))


def to_html(description: str) -> str:
    """Paragraphs, lists, emphasis and links. No pictures: they tell a third party who reads."""
    if not _HAS_LAYOUT.search(description):
        description = description.strip().replace("\n", "<br>")
    writer = _Writer()
    writer.feed(description)
    writer.close()
    return "".join(writer.out)


def excerpt(description: str, length: int = 300) -> str:
    """The beginning, as plain text."""
    text = html.unescape(_TAG.sub(" ", to_html(description)))
    return " ".join(text.split())[:length]
