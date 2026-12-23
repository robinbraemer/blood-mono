"""Blood under a letter: strands that hang from it, and drops that fall from the longest one.

Two axes move it. DRIP lets the strands grow, FALL is the time of the falling drops, and at 100 they are where they were
at 0, so it can run in a loop.
"""

import random
from array import array
from dataclasses import dataclass, field
from itertools import pairwise

from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphCoordinates
from fontTools.ttLib.tables.ttProgram import Program
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from shapely.geometry import LineString, Polygon

Point = tuple[float, float]
Region = dict[str, tuple[float, float, float]]

STEPS = 16  # positions of a falling drop that are stored, the font interpolates between them
OVERLAP = 0x40


@dataclass
class Shape:
    """An outline at rest, and where its points go in a region of the axes."""

    points: list[Point] = field(default_factory=list)
    on_curve: list[int] = field(default_factory=list)
    ends: list[int] = field(default_factory=list)
    moves: list[tuple[Region, int, list[Point]]] = field(default_factory=list)

    def add(self, rest: list[Point], on_curve: list[int], moves: list[tuple[Region, list[Point]]]) -> None:
        first = len(self.points)
        self.points += rest
        self.on_curve += on_curve
        self.ends.append(len(self.points) - 1)
        for region, there in moves:
            self.moves.append((region, first, [(x - a, y - b) for (a, b), (x, y) in zip(rest, there)]))

    def glyph(self) -> Glyph:
        glyph = Glyph()
        glyph.numberOfContours = len(self.ends)
        glyph.coordinates = GlyphCoordinates([(round(x), round(y)) for x, y in self.points])
        glyph.flags = array("B", self.on_curve)
        glyph.flags[0] |= OVERLAP
        glyph.endPtsOfContours = self.ends
        glyph.program = Program()
        glyph.program.fromBytecode(b"")
        return glyph

    def variations(self) -> list[TupleVariation]:
        rows: dict[tuple, list[Point]] = {}
        for region, first, deltas in self.moves:
            row = rows.setdefault(tuple(sorted(region.items())), [(0, 0)] * (len(self.points) + 4))
            row[first : first + len(deltas)] = [(round(x), round(y)) for x, y in deltas]
        return [TupleVariation(dict(region), row) for region, row in rows.items()]


def ink(glyph_set, name: str):
    """The outline of a letter as an area."""
    pen = DecomposingRecordingPen(glyph_set)
    glyph_set[name].draw(pen)
    outlines: list[list[Point]] = []
    for command, points in pen.value:
        if command == "moveTo":
            outlines.append([points[0]])
        elif command == "lineTo":
            outlines[-1].append(points[0])
        elif command == "qCurveTo":
            *controls, end = points
            middles = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in pairwise(controls)]
            for control, to in zip(controls, [*middles, end]):
                start = outlines[-1][-1]
                for t in (0.2, 0.4, 0.6, 0.8, 1):
                    outlines[-1].append(tuple((1 - t) ** 2 * a + 2 * t * (1 - t) * c + t * t * b for a, c, b in zip(start, control, to)))
    area = Polygon()
    for polygon in sorted((Polygon(o).buffer(0) for o in outlines), key=lambda p: -p.area):
        area = area.symmetric_difference(polygon)  # the outlines don't overlap, one inside another is a hole
    return area


def lowest(area, x: float) -> float | None:
    hit = area.intersection(LineString([(x, -900), (x, 1500)]))
    return None if hit.is_empty else hit.bounds[1]


def places(area, rnd: random.Random) -> list[int]:
    """Up to three positions where the letter ends at the bottom and is wide enough to drip."""
    left, _, right, _ = area.bounds
    edge = {x: lowest(area, x) for x in range(int(left), int(right) + 1, 4)}
    flat = []
    for x, y in edge.items():
        around = [edge.get(x + d) for d in range(-28, 29, 4)]
        if None not in around and y <= min(around) + 9:
            flat.append(x)
    rnd.shuffle(flat)
    chosen: list[int] = []
    for x in flat:
        if all(abs(x - other) > 120 for other in chosen):
            chosen.append(x)
    return sorted(chosen[: rnd.choice([1, 2, 2, 3])])


def oval(x: float, y: float, rx: float, ry: float) -> list[Point]:
    corners = [(1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0), (-1, 1), (0, 1), (1, 1)]
    return [(x + rx * a, y + ry * b) for a, b in corners]


def tear(x: float, y: float, size: float) -> list[Point]:
    right = [(0.3, 1.45), (0.82, 0.75), (1.25, 0.05), (0.85, -0.72), (0.45, -1.05)]
    outline = [(0, 2.5), *right, (0, -1.05), *((-a, b) for a, b in reversed(right))]
    return [(x + a * size, y + b * size) for a, b in outline]


def drips(letter: str, variant: int, area) -> tuple[Shape, Shape]:
    """The blood of a letter and the light on it. The same letter and variant always give the same shapes."""
    rnd = random.Random(f"{letter}{variant}")
    red, shine = Shape(), Shape()
    spots = places(area, rnd)
    longest = rnd.randrange(len(spots))
    for n, x in enumerate(spots):
        width = rnd.uniform(50, 68)
        top = lowest(area, x)
        length = rnd.uniform(290, 520) if n == longest else rnd.uniform(110, 250)
        tip = top - length

        def root(side: int) -> Point:
            """Where the strand leaves the letter, following its edge as far as it is about level."""
            d = 0
            while d < 1.6 * width and (y := lowest(area, x + side * (d + 3))) is not None and abs(y - top) < 26:
                d += 3
            return x + side * d, lowest(area, x + side * d) + 5

        # half of the strand from the letter down: (distance from the middle, height, is it on the curve)
        half = [
            (0.5, top - 3, 0),
            (0.46, top - min(64, length * 0.4), 1),
            (0.34, tip + width * 1.7, 0),
            (0.46, tip + width * 1.05, 1),
            (0.6, tip + width * 0.66, 0),
            (0.56, tip + width * 0.4, 1),
            (0.46, tip, 0),
        ]
        down = [(x + k * width, y) for k, y, _ in half]
        up = [(x - k * width, y) for k, y, _ in reversed(half)]
        on = [o for *_, o in half]
        grown = [(x, top + 30), root(1), *down, (x, tip), *up, root(-1)]
        hidden = [grown[0], *((a, max(b, top + 14)) for a, b in grown[1:])]
        grow = {"DRIP": (round(rnd.uniform(0, 0.45), 3), 1.0, 1.0)}
        red.add(hidden, [1, 1, *on, 1, *reversed(on), 1], [(grow, grown)])
        inside = (x, top + 20)
        shine.add([inside] * 8, [1, 0] * 4, [(grow, oval(x - width * 0.22, tip + width * 0.72, width * 0.13, width * 0.3))])
        if n == longest:
            falling_drop(red, shine, x, tip, inside, width * 0.72, rnd)
    return red, shine


def falling_drop(red: Shape, shine: Shape, x: float, tip: float, inside: Point, radius: float, rnd: random.Random) -> None:
    phase, depth = rnd.random(), rnd.uniform(850, 1150)

    def at(time: float) -> tuple[list[Point], list[Point]]:
        t = (time + phase) % 1
        if t < 0.3:  # it swells at the tip,
            size = t / 0.3
            y = tip + radius * (0.7 - 0.9 * size)
        else:  # falls faster and faster, and shrinks to nothing
            fall = (t - 0.3) / 0.7
            size = min(1, (1 - fall) / 0.22)
            y = tip - radius * 0.2 - depth * fall * fall
        light = oval(x - 0.3 * radius, y - 0.1 * radius, 0.13 * radius * size, 0.3 * radius * size)
        return tear(x, y, radius * size), light

    bleeding = {"DRIP": (0.45, 1.0, 1.0)}
    for part, shape in enumerate((red, shine)):
        start = at(0)[part]
        rest = [inside] * len(start)
        moves = [(bleeding, start)]
        for step in range(1, STEPS):
            now = at(step / STEPS)[part]
            there = [(r[0] + b[0] - a[0], r[1] + b[1] - a[1]) for r, a, b in zip(rest, start, now)]
            moves.append((bleeding | {"FALL": ((step - 1) / STEPS, step / STEPS, (step + 1) / STEPS)}, there))
        shape.add(rest, [1, 0] * (len(start) // 2), moves)
