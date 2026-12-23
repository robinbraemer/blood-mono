# /// script
# requires-python = ">=3.12"
# dependencies = ["fonttools==4.69.1", "numpy==2.3.5", "shapely==2.2.0", "uharfbuzz==0.57.0"]
# ///
"""Prints when and where the drops of the film land, and how they fall, as JSON.

It asks the font: a line is shaped like in the browser, and the glyph of a letter names its drop.
"""

import json
import re
import sys
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTFont

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
from drips import lands, path  # noqa: E402

file = ROOT / "fonts/BloodMono.ttf"
font, shaper = TTFont(file), hb.Font(hb.Face(hb.Blob.from_file_path(str(file))))


def drops(text: str, features: dict[str, bool]) -> list[dict]:
    """Row and column of each letter with a drop, how far right of the letter's start it falls, in em, and at which FALL."""
    found = []
    for row, line in enumerate(text.split("\n")):
        buffer = hb.Buffer()
        buffer.add_str(line)
        buffer.guess_segment_properties()
        hb.shape(shaper, buffer, features)
        for column, info in enumerate(buffer.glyph_infos):
            for layer in font["COLR"].ColorLayers.get(shaper.glyph_to_string(info.codepoint), []):
                if re.search(r"\.blood\d+drop$", layer.name):
                    part = font["glyf"][layer.name].components[0]
                    number = int(part.glyphName.removeprefix("blood"))
                    found.append({"row": row, "column": column, "right": part.x / font["head"].unitsPerEm, "fall": lands(number), "number": number})
    return found


code = (ROOT / "video/code.blood").read_text().rstrip()
found = {"code": drops(code, {}), "headline": drops("blood mono", {"ss01": True})}
found["paths"] = {drop["number"]: [(fall, y / 1000) for fall, y in path(drop["number"])] for drop in found["code"]}
print(json.dumps(found))
