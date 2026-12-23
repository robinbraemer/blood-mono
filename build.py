# /// script
# requires-python = ">=3.12"
# dependencies = ["fonttools==4.69.1", "brotli==1.2.1", "numpy==2.3.5", "shapely==2.2.0", "skia-pathops==0.9.2"]
# ///
"""Builds fonts/BloodMono.ttf and .woff2 from Geist Mono: uv run build.py"""

from pathlib import Path

from fontTools.colorLib.builder import buildCPAL
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.scaleUpem import scale_upem
from fontTools.varLib.instancer import OverlapMode, instantiateVariableFont

from drips import DROPS, TIPS, drips, drop, ink
from rules import BLEEDING, OPERATORS, VARIANTS, WORD, feature_code, glyph, machine_glyphs

ROOT = Path(__file__).parent
VERSION = "0.1"

COLORS = {  # light, dark
    "keyword": ("c40d1e", "f5162c"),
    "comment": ("8d8589", "7d7379"),
    "string": ("7a4a12", "e2b27e"),
    "escape": ("b8501a", "ff9360"),
    "type": ("17567a", "8cc8de"),
    "number": ("6a3d8a", "c9a4e8"),
    "call": ("120d0f", "ffffff"),
    "attribute": ("a04a62", "e08aa0"),
    "operator": ("7d7579", "8f858b"),
    "shade": ("830612", "9e0a1a"),
    "shine": ("f6c4c9", "fdd2d6"),
}
COLOR = {name: n for n, name in enumerate(COLORS)}


def geist(file: str, weight: int) -> TTFont:
    return instantiateVariableFont(TTFont(ROOT / "geist" / file), {"wght": weight}, overlap=OverlapMode.REMOVE)


regular, bold, italic = geist("GeistMono[wght].ttf", 400), geist("GeistMono[wght].ttf", 700), geist("GeistMono-Italic[wght].ttf", 400)

# ASCII, Latin, and what turns up in comments and strings: dashes, quotes, arrows, a few signs and box drawing
wanted = [*range(0x20, 0x7F), *range(0xA0, 0x180), *range(0x2010, 0x2027), *range(0x2190, 0x2194), *range(0x2500, 0x2580)]
wanted += [ord(c) for c in "€⇒−∞≈≠≤≥✓"]
charset = "".join(chr(c) for c in sorted(wanted) if all(c in font.getBestCmap() for font in (regular, bold, italic)))

glyphs = {}
layers = {}  # a glyph with a color: what is drawn in which color
variations = {}


def outline(font: TTFont, char: str):
    recording = DecomposingRecordingPen(font.getGlyphSet())
    font.getGlyphSet()[font.getBestCmap()[ord(char)]].draw(recording)
    pen = TTGlyphPen(None)
    recording.replay(pen)
    return pen.glyph()


def same_as(name: str, x: int = 0, y: int = 0):
    pen = TTGlyphPen({name: None})
    pen.addComponent(name, (1, 0, 0, 1, x, y))
    return pen.glyph()


def missing():
    pen = TTGlyphPen(None)
    for box in ([(80, 0), (80, 700), (520, 700), (520, 0)], [(130, 50), (470, 50), (470, 650), (130, 650)]):
        pen.moveTo(box[0])
        for point in box[1:]:
            pen.lineTo(point)
        pen.closePath()
    return pen.glyph()


glyphs[".notdef"] = missing()
for char in charset:
    glyphs[glyph(char)] = outline(regular, char)
    glyphs[glyph(char, "italic")] = outline(italic, char)

for color, chars in {
    "comment": charset, "string": charset, "escape": charset,
    "type": WORD, "number": WORD + ".+-", "call": WORD, "attribute": WORD + "@.#", "operator": OPERATORS,
}.items():  # fmt: skip
    for char in chars:
        shape = glyph(char, "italic" if color == "comment" else "")
        glyphs[glyph(char, color)] = same_as(shape)
        layers[glyph(char, color)] = [(shape, COLOR[color])]

for number in range(DROPS):
    _, parts = drop(number)
    for part, outlines in parts.items():
        glyphs[f"{part}{number}"], variations[f"{part}{number}"] = outlines.glyph(), outlines.variations()

for char in BLEEDING:
    shape = glyph(char, "bold")
    glyphs[shape] = outline(bold, char)
    glyphs[glyph(char, "keyword")] = same_as(shape)
    layers[glyph(char, "keyword")] = [(shape, COLOR["keyword"])]
    area = ink(bold.getGlyphSet(), bold.getBestCmap()[ord(char)])
    for n in range(1, VARIANTS + 1):
        threads, (x, number) = drips(char, n, area)
        drawn = []
        for part in ("blood", "shade", "shine"):
            thread, end, falling = (glyph(char, f"{part}{n}{piece}") for piece in ("", "end", "drop"))
            glyphs[thread], variations[thread] = threads[part].glyph(), threads[part].variations()
            glyphs[end], variations[end] = threads[f"{part}end"].glyph(), threads[f"{part}end"].variations()
            glyphs[falling] = same_as(f"{part}{number}", x, TIPS[number % len(TIPS)])  # letters share the drops
            color = COLOR["keyword" if part == "blood" else part]
            drawn += [(thread, color), (end, color), (falling, color)]
            if part == "blood":
                drawn.append((shape, color))
        glyphs[glyph(char, f"keyword{n}")] = same_as(shape)
        layers[glyph(char, f"keyword{n}")] = drawn

for char, state in machine_glyphs(charset):
    glyphs[glyph(char, state)] = TTGlyphPen(None).glyph()  # replaced before anything is drawn

order = list(glyphs)
width = regular["hmtx"][regular.getBestCmap()[ord("a")]][0]
hhea, os2 = regular["hhea"], regular["OS/2"]

font = FontBuilder(1000, isTTF=True)
font.setupGlyphOrder(order)
font.setupCharacterMap({ord(char): glyph(char) for char in charset})
font.setupGlyf(glyphs)
font.setupHorizontalMetrics({name: (width, getattr(glyphs[name], "xMin", 0)) for name in order})
font.setupHorizontalHeader(ascent=hhea.ascent, descent=hhea.descent, lineGap=hhea.lineGap)
font.setupNameTable({
    "copyright": "Copyright (c) 2026 The Blood Mono Authors. Based on Geist Mono, Copyright (c) 2023 Vercel, in collaboration with basement.studio",
    "familyName": "Blood Mono", "styleName": "Regular", "fullName": "Blood Mono", "psName": "BloodMono-Regular",
    "uniqueFontIdentifier": f"Blood Mono {VERSION}", "version": f"Version {VERSION}00",
    "licenseDescription": "This Font Software is licensed under the SIL Open Font License, Version 1.1.", "licenseInfoURL": "https://openfontlicense.org",
})  # fmt: skip
font.setupOS2(
    sTypoAscender=os2.sTypoAscender, sTypoDescender=os2.sTypoDescender, sTypoLineGap=os2.sTypoLineGap,
    usWinAscent=os2.usWinAscent, usWinDescent=1800,  # room for the blood
    sxHeight=os2.sxHeight, sCapHeight=os2.sCapHeight, panose=os2.panose, achVendID="NONE",
    version=4, fsSelection=0b11000000,  # regular, and lines as high as the typographic metrics say, in spite of that room
)  # fmt: skip
font.setupPost(isFixedPitch=1)
font.setupFvar([("DRIP", 0, 0, 100, "Drip"), ("FALL", 0, 0, 100, "Fall")], [])
font.setupGvar(variations)
font.setupCOLR(layers, version=0)
palettes = [[tuple(int(pair[i][n : n + 2], 16) / 255 for n in (0, 2, 4)) + (1,) for pair in COLORS.values()] for i in (0, 1)]
font.font["CPAL"] = buildCPAL(palettes, paletteTypes=[1, 2])  # font-palette: light | dark
addOpenTypeFeaturesFromString(font.font, feature_code(charset, order))

# Geist is drawn on a grid of 1000 units. That is too coarse for a drop, its outline would have corners.
scale_upem(font.font, 4000)
for name, (advance, _) in font.font["hmtx"].metrics.items():
    font.font["hmtx"][name] = advance, getattr(font.font["glyf"][name], "xMin", 0)

# the same input gives the same file
font.font.recalcTimestamp = False
font.font["head"].created = font.font["head"].modified = regular["head"].modified
(ROOT / "fonts").mkdir(exist_ok=True)
for flavor, file in ((None, "BloodMono.ttf"), ("woff2", "BloodMono.woff2")):
    font.font.flavor = flavor
    if flavor:
        font.font["post"].formatType = 3  # the names of the glyphs are only for people, leave them out on the web
    font.save(ROOT / "fonts" / file)
    print(f"fonts/{file}  {(ROOT / 'fonts' / file).stat().st_size / 1000:.0f} KB")
