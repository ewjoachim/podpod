"""Generate podpod's logo: a big "P" with a small "od²" tucked into its lower-right corner.

The glyphs are Leckerli One (SIL Open Font License), converted to SVG paths so the logo
doesn't depend on the font being installed. Usage:

    uv run --no-project --with fonttools python web/logo/make_logo.py LeckerliOne.ttf

Writes web/logo/logo.svg, web/public/favicon.svg and the square app icon
web/public/icon.svg; web/logo/render.cjs turns the app icon into the PNGs iOS wants.
"""

import sys
from pathlib import Path

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

ACCENT = "#e8590c"
HERE = Path(__file__).parent
PUBLIC = HERE.parent / "public"

# Layout, in font units of the big P (tuned by eye; see the README next to this script).
SMALL = 0.34  # size of "od²" relative to "P"
SMALL_X = 315  # where "od²" starts, from the P's left edge (just right of the stem)
SMALL_BASELINE_DY = 0  # "od²" sits on the P's baseline
SUP = 0.62  # size of "²" relative to "od", and how high it rides
SUP_RISE = 400


def glyph_path(font: TTFont, char: str, transform: tuple[float, ...]) -> tuple[str, tuple[float, float, float, float]]:
    gs = font.getGlyphSet()
    name = font.getBestCmap()[ord(char)]
    pen = SVGPathPen(gs)
    gs[name].draw(TransformPen(pen, transform))
    bounds = BoundsPen(gs)
    gs[name].draw(TransformPen(bounds, transform))
    assert bounds.bounds is not None
    return pen.getCommands(), bounds.bounds


def advance(font: TTFont, char: str) -> int:
    return font["hmtx"][font.getBestCmap()[ord(char)]][0]


def build(font: TTFont) -> tuple[list[str], tuple[float, float, float, float]]:
    """Paths in font units, y pointing up, baseline at 0."""
    paths: list[str] = []
    boxes = []
    d, box = glyph_path(font, "P", (1, 0, 0, 1, 0, 0))
    paths.append(d)
    boxes.append(box)
    x = SMALL_X
    for char in "od":
        d, box = glyph_path(font, char, (SMALL, 0, 0, SMALL, x, SMALL_BASELINE_DY))
        paths.append(d)
        boxes.append(box)
        x += advance(font, char) * SMALL
    s = SMALL * SUP
    d, box = glyph_path(font, "2", (s, 0, 0, s, x - 15, SUP_RISE * SMALL))
    paths.append(d)
    boxes.append(box)
    xs = [b[0] for b in boxes] + [b[2] for b in boxes]
    ys = [b[1] for b in boxes] + [b[3] for b in boxes]
    return paths, (min(xs), min(ys), max(xs), max(ys))


def svg(paths: list[str], bounds: tuple[float, float, float, float], *, size: int, pad: float,
        fill: str, background: str | None, radius: float = 0) -> str:
    x0, y0, x1, y1 = bounds
    w, h = x1 - x0, y1 - y0
    scale = size * (1 - 2 * pad) / max(w, h)
    # Centre the artwork, flipping y (fonts are y-up, SVG is y-down).
    tx = (size - w * scale) / 2 - x0 * scale
    ty = (size + h * scale) / 2 + y0 * scale
    bg = f'<rect width="{size}" height="{size}" rx="{radius}" fill="{background}"/>' if background else ""
    body = "".join(f'<path d="{d}"/>' for d in paths)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}">'
        f'{bg}<g fill="{fill}" transform="translate({tx:.2f} {ty:.2f}) scale({scale:.5f} {-scale:.5f})">{body}</g></svg>\n'
    )


def main() -> None:
    font = TTFont(sys.argv[1])
    paths, bounds = build(font)
    # White on orange everywhere. The page logo and favicon carry their own rounded tile;
    # the app icon fills the square because iOS rounds the corners itself.
    (HERE / "logo.svg").write_text(svg(paths, bounds, size=512, pad=0.14, fill="#fff", background=ACCENT, radius=112))
    (PUBLIC / "favicon.svg").write_text(svg(paths, bounds, size=64, pad=0.08, fill="#fff", background=ACCENT, radius=14))
    (PUBLIC / "icon.svg").write_text(svg(paths, bounds, size=512, pad=0.16, fill="#fff", background=ACCENT))

if __name__ == "__main__":
    main()
