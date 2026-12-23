"""Blood under a letter: threads that run down from it, and drops that tear off from the longest one.

The drops are frames of the simulation in physics.py. Two axes move the blood. DRIP lets the threads run down, FALL is
the time from one drop to the next, and at 100 everything is where it was at 0, so it can run in a loop. In 4.6 seconds
that is slow motion, about seven times slower than real blood.
"""

import json
import math
import random
from array import array
from bisect import bisect_right
from dataclasses import dataclass, field
from functools import partial
from itertools import pairwise
from pathlib import Path

import numpy as np
from numpy.polynomial.legendre import legvander
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphCoordinates
from fontTools.ttLib.tables.ttProgram import Program
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from shapely.geometry import LineString, Polygon

Point = tuple[float, float]
Region = dict[str, tuple[float, float, float]]
Outline = tuple[list[Point], list[int]]  # points, and whether the outline goes through them or is pulled by them

OVERLAP = 0x40
VISCOSITY = 0.0038  # of blood over its density, in mm2/ms
SCALE = 22  # units of the font for a millimeter
FLOOR = -1750  # where drops land: the next line, if lines are 1.75 em apart
TIPS = (-330, -420, -510)  # how far threads with drops run down
DROPS = 12  # drops that fall at different times
COLLAR = 36  # so much of the end of a thread moves with the drop
SHADE = 0.46  # how much of a thread lies in the shade, in its half width
HIDDEN = 3  # points of a hanging drop that close it inside of the thread
DETAIL = 1.2  # how far, in units, an outline between two stored moments may be from the simulation
DRIPPING = (0.96, 1.0, 1.0)  # drops only fall when the thread has run all the way down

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
        glyph.coordinates = GlyphCoordinates(self.points)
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
            row[first : first + len(deltas)] = deltas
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
    foot = min(edge[x] for x in flat) + 60
    chosen = [next(x for x in flat if edge[x] < foot)]  # at least one where the letter stands
    for x in flat:
        if all(abs(x - other) > 120 for other in chosen):
            chosen.append(x)
    return sorted(chosen[: rnd.choice([1, 2, 2, 3])])


def smooth(line: list[Point]) -> Outline:
    """A closed outline without corners through all of these points.

    It is a quadratic B-spline, which is what outlines of fonts are made of: every point here lies in the middle of a
    piece, and the solution gives the points that pull the pieces.
    """
    n = len(line)
    system = 6 * np.eye(n) + np.roll(np.eye(n), 1, axis=0) + np.roll(np.eye(n), -1, axis=0)
    pulls = np.linalg.solve(system, 8 * np.array(line))
    start = (pulls[-1] + pulls[0]) / 2
    return [tuple(p) for p in (start, *pulls)], [1] + [0] * n


def edge(line: list[Point]) -> Outline:
    """The same with two ends."""
    n = len(line) - 2
    system = 6 * np.eye(n) + np.eye(n, k=1) + np.eye(n, k=-1)
    wanted = 8 * np.array(line[1:-1])
    system[0, 0] = system[-1, -1] = 5
    wanted[0] -= 2 * np.array(line[0])
    wanted[-1] -= 2 * np.array(line[-1])
    return [line[0], *(tuple(p) for p in np.linalg.solve(system, wanted)), line[-1]], [1] + [0] * n + [1]


def join(*parts: Outline) -> Outline:
    """One outline of several edges, with corners between them."""
    return [p for points, _ in parts for p in points], [o for _, on in parts for o in on]


def around(half: list[Point]) -> Outline:
    """The whole outline of something round, from the right half of it, top to bottom."""
    return smooth(half + [(-x, y) for x, y in reversed(half[1:-1])])


def shade(half: list[Point], hangs: bool = False) -> Outline:
    """The side that is turned away from the light, a crescent on the lower right. One that hangs goes on in the thread."""
    if hangs:
        half = half[HIDDEN:]  # it starts within the shade of the thread
    wide = max(x for x, _ in half)
    thickest = 0.44 * min(wide, 1.4 * (max(y for _, y in half) - half[-1][1]) + 0.01)
    line = [(0.985 * x, y) for x, y in half] + [(-0.985 * x, y) for x, y in half[-2:-4:-1]]  # a little around the bottom
    middle, bottom = max(half)[1], half[-1][1]
    inner, last = [], len(line) - 1
    for i, (x, y) in enumerate(line):
        thick = thickest * math.sin(math.pi * (i / last) ** 1.3)
        if hangs:
            thick = math.hypot(thick, SHADE * SCALE * (1 - (i / last) ** 1.5) ** 2)
            if y > middle:  # the neck is thin
                thick = min(thick, 1.1 * x + 0.5)
        # it reaches to the left, and further down more and more to where the light comes from
        down = min(max((middle - y) / max(middle - bottom, 1), 0), 1)
        dx, dy = -0.5 * wide - x, 0.5 * (middle - bottom) + middle - y
        far = math.hypot(dx, dy) or 1
        inner.append((x + thick * (down * dx / far - (1 - down)), y + thick * down * dy / far) if i < last else (x, y))
    return join(edge(line), edge(inner[::-1]))


def oval(x: float, y: float, rx: float, ry: float, lean: float = 0) -> Outline:
    turns = [2 * math.pi * i / 8 for i in range(8)]
    return smooth([(x + rx * math.cos(a) + lean * math.sin(a), y - ry * math.sin(a)) for a in turns])


def light(half: list[Point]) -> Outline:
    """The reflection of a window, up on the left, where the drop is widest."""
    wide, middle = max(half)
    height = max(middle - half[-1][1], 1)
    return oval(-0.42 * wide, middle + 0.3 * height, 0.13 * wide, 0.27 * height, 0.07 * wide)


def light_below(half: list[Point]) -> Outline:
    """The same on a drop that has landed."""
    wide, bottom, top = max(half)[0], half[-1][1], half[0][1]
    return oval(-0.4 * wide, bottom + 0.68 * (top - bottom), 0.16 * wide, 0.09 * (top - bottom), 0.02 * wide)


class Simulation:
    HANGING, FALLING = 24, 13  # points along one side

    def __init__(self) -> None:
        record = json.loads(Path(__file__).with_name("drop.json").read_text())
        self.period = record["period"]
        self.hangs, self.falls = record["hanging"], record["falling"]

    @staticmethod
    def side(frames: list, time: float) -> list[Point]:
        """The right half at some time, in units, below the end of the thread."""
        after = min(max(bisect_right(frames, time, key=lambda f: f[0]), 1), len(frames) - 1)
        (t0, z0, r0), (t1, z1, r1) = frames[after - 1], frames[after]
        k = min(max((time - t0) / (t1 - t0), 0), 1)
        return [(SCALE * ((1 - k) * a + k * b), SCALE * ((k - 1) * c - k * d)) for a, b, c, d in zip(r0, r1, z0, z1)]

    @staticmethod
    def evenly(line: list[Point], count: int, corner: float = 0) -> list[Point]:
        """As many points as wanted, all as far apart along the line, without the small steps between the slices.

        `corner` is how far along the line a corner is, which gets much rounder than the rest.
        """
        x, y = np.array(line).T
        way = np.concatenate([[0], np.cumsum(np.hypot(np.diff(x), np.diff(y)))])

        def at(where):  # the line goes on in the other half, and straight up at a thread
            back = way[-1] - np.abs(way[-1] - where)
            side = np.where(where > way[-1], -1, 1)
            if corner:
                return side * np.interp(back, way, x), np.interp(back, way, y) + np.maximum(-where, 0)
            return side * np.sign(where + 1e-9) * np.interp(np.abs(back), way, x), np.interp(np.abs(back), way, y)

        stops = np.linspace(0, way[-1], count)
        # the slices can't be round at the ends, there it needs more
        ends = np.minimum(way[-1] - stops, np.inf if corner else stops)
        reach = np.minimum(5 + 9 * np.exp(-((ends / 12) ** 2)), way[-1] / 6)
        if corner:
            reach = np.maximum(reach, 0.75 * (COLLAR - np.abs(stops - corner)))
        steps = np.linspace(-1, 1, 41)
        weights = 1 + np.cos(np.pi * steps)
        xs, ys = at(stops[:, None] + reach[:, None] * steps[None, :])
        xs, ys = xs @ weights / weights.sum(), ys @ weights / weights.sum()
        xs[-1] = 0
        return list(zip(xs.tolist(), ys.tolist()))

    def hanging(self, time: float) -> list[Point]:
        """In the simulation it hangs from the edge of a tube. Here the end of the thread moves with it."""
        line = [(SCALE, COLLAR + 8), *self.side(self.hangs, time)]
        line = self.evenly(line, self.HANGING - HIDDEN, corner=COLLAR + 8)
        top = COLLAR + 8
        return [(0, top + 14), (0.62 * SCALE, top + 11), (0.93 * SCALE, top + 6), *line]

    def falling(self, time: float) -> list[Point]:
        """The drop in the air, as a sum of waves around it. The slices know nothing of what stops the short ones.

        Lamb: the wave with n bumps gets weaker by e in R^2 / ((n - 1) (2n + 1) nu). That is 180 ms for the wobble that
        one sees, and 5 ms for ten bumps.
        """
        line = self.side(self.falls, time)
        rough = np.array(self.evenly(line, self.FALLING))
        x, y = np.array(line).T
        width = np.abs(np.gradient(y))
        middle = (y * x**2 * width).sum() / (x**2 * width).sum()
        angle, far = np.arctan2(x, y - middle), np.hypot(x, y - middle)
        weight = np.sqrt(np.hypot(np.gradient(x), np.gradient(y)) + 1e-9)
        n = np.arange(15)
        waves = np.linalg.lstsq(legvander(np.cos(angle), 14) * weight[:, None], far * weight, rcond=None)[0]
        waves[3:] *= np.exp(-(n[3:] - 1) * (2 * n[3:] + 1) * VISCOSITY / (waves[0] / SCALE) ** 2 * time)
        turns = np.linspace(0, np.pi, self.FALLING)
        far = legvander(np.cos(turns), 14) @ waves
        smooth = np.stack([far * np.sin(turns), middle + far * np.cos(turns)], axis=1)
        torn = math.exp(-time / 1.2)  # the point that is left where it tore off is no sum of a few waves
        return [tuple(point) for point in (torn * rough + (1 - torn) * smooth).tolist()]

    def lands(self, depth: float) -> float:
        """When the drop touches something this far below the thread."""
        return next(t for t, z, _ in self.falls if z[-1] * SCALE >= depth)

    def landed(self, time: float, depth: float) -> list[Point]:
        """The drop on the ground, `time` after it touched it. The volume stays the same until it soaks in.

        It spreads to 2.8 times its width, after Pasandideh-Fard et al. (1996) for this speed and this liquid. That takes
        8/3 of the time in which it falls its own height. Then it draws back a little and is a flat dome.
        """
        volume, speed = 26.3, 1.08  # mm3, mm/ms
        width = (6 * volume / math.pi) ** (1 / 3)
        spread, back, soak = 8 * width / (3 * speed), 25, 290
        widest, rest = 1.4 * width, 1.05 * width
        if time < spread:
            radius = width / 2 + (widest - width / 2) * math.sqrt(time / spread)
        else:
            radius = rest + (widest - rest) * math.exp(-(time - spread) / back * 2)
        left = max(0, 1 - max(0, time - 60) / (soak - 60))
        height = 2 * volume / (math.pi * radius**2) * left  # of a flat dome with this volume
        if time < spread:  # the top of it is still falling
            height = max(height, (width - speed * time) * (1 - time / spread))
        radius *= left**0.35
        half, middle = [], self.FALLING // 2
        for i in range(self.FALLING):
            if i <= middle:  # the dome from the top to its edge
                angle = math.pi / 2 * i / middle
                half.append((radius * math.sin(angle), height * math.cos(angle)))
            else:  # the ground, back to the middle
                half.append((radius * (self.FALLING - 1 - i) / middle, 0))
        return [(SCALE * x, SCALE * y - depth) for x, y in half]


simulation = Simulation()


def moments(show, period: float, always: list[float]) -> list[float]:
    """As few times as possible, so that straight movement between them stays close to what `show` gives."""

    def off(start: float, end: float) -> tuple[float, float]:
        first, last = show(start), show(end)
        worst = (0.0, start)
        for n in range(1, 12):
            time = start + (end - start) * n / 12
            for a, b, c in zip(first, last, show(time)):
                k = n / 12
                worst = max(worst, (math.hypot(a[0] + (b[0] - a[0]) * k - c[0], a[1] + (b[1] - a[1]) * k - c[1]), time))
        return worst

    times = sorted({0.0, period, *always})
    checked = 0
    while checked < len(times) - 1:
        start, end = times[checked], times[checked + 1]
        distance, time = off(start, end)
        if distance > DETAIL and end - start > 0.6:
            times.insert(checked + 1, time)
        else:
            checked += 1
    return times


def head_start(number: int) -> float:
    """How old the drop is when FALL is 0, so that they don't all fall together."""
    return (number * 0.618034) % 1 * simulation.period


def lands(number: int) -> float:
    """The FALL, from 0 to 100, at which a drop hits the next line."""
    return (simulation.lands(TIPS[number % len(TIPS)] - FLOOR) - head_start(number)) / simulation.period % 1 * 100


def path(number: int) -> list[tuple[float, float]]:
    """How far the lowest point of a drop is above the line it hangs from, at a FALL since it tore off, until it lands."""
    tip, period = TIPS[number % len(TIPS)], simulation.period
    touch = simulation.lands(tip - FLOOR)
    before = [(t - period, simulation.hanging(t)) for t in np.linspace(0.5 * period, 0.9999 * period, 120)]
    after = [(t, simulation.falling(t)) for t in np.linspace(0, touch, 120)]
    return [(time / period * 100, tip + min(y for _, y in line)) for time, line in before + after]


def drop(number: int) -> tuple[int, dict[str, Shape]]:
    """What hangs and falls at the end of a thread, with the end of the thread at (0, 0), and which of TIPS it is for."""
    tip = TIPS[number % len(TIPS)]
    depth = tip - FLOOR
    period, touch = simulation.period, simulation.lands(tip - FLOOR)
    gone = touch + 290
    phase = head_start(number)
    nothing = [(0, 0)] * Simulation.FALLING

    def falling(time: float) -> list[Point]:
        if time < touch:
            return simulation.falling(time)
        return simulation.landed(time - touch, depth) if time < gone else nothing

    def parts(time: float) -> dict[str, list[Outline]]:
        hang, fall = simulation.hanging(time), falling(time)
        return {
            "blood": [around(hang), around(fall)],
            "shade": [shade(hang, hangs=True), shade(fall)],
            "shine": [light(hang[HIDDEN:]), light(fall) if time < touch else light_below(fall)],
        }

    def everything(time: float) -> list[Point]:
        return simulation.hanging(time) + falling(time)

    # At the end of the period the drop tears off: what hung there is now two. Both sides of a jump are stored.
    jump = period / 16384 * 2
    times = moments(everything, period - jump, [touch - jump, touch, touch + 3, touch + 9, gone - jump, gone])
    shapes = {}
    for part in ("blood", "shade", "shine"):
        shapes[part] = Shape()
        for contour in range(2):
            now, on = parts(phase)[part][contour]
            rest = [(0, 0)] * len(now)
            keys = sorted(((t - phase) % period / period, t) for t in times)
            moves = [({"DRIP": DRIPPING}, now)]
            stops = [0.0, *(k for k, _ in keys if 0 < k < 1), 1.0]
            for before, (at, time), after in zip(stops, [k for k in keys if 0 < k[0] < 1], stops[2:]):
                there, _ = parts(time)[part][contour]
                moves.append(({"DRIP": DRIPPING, "FALL": (before, at, after)}, [(x - a, y - b) for (a, b), (x, y) in zip(now, there)]))
            shapes[part].add(rest, on, moves)
    return tip, shapes


def drips(letter: str, variant: int, area) -> tuple[dict[str, Shape], tuple[int, int]]:
    """The threads of a letter, and which drop falls where. The same letter and variant always give the same.

    Threads and their ends overlap, so they are glyphs of their own: WebKit leaves holes where one glyph overlaps itself.
    """
    rnd = random.Random(f"{letter}{variant}")
    shapes = {part + piece: Shape() for part in ("blood", "shade", "shine") for piece in ("", "end")}
    spots = places(area, rnd)
    ground = min(lowest(area, x) for x in spots) + 60
    longest = rnd.choice([n for n, x in enumerate(spots) if lowest(area, x) < ground])
    number = rnd.randrange(DROPS)
    for n, x in enumerate(spots):
        top = lowest(area, x)
        drips_off = n == longest
        tip = TIPS[number % len(TIPS)] if drips_off else top - rnd.uniform(60, 190)
        full = simulation.period * (0.35 if drips_off else rnd.uniform(0.12, 0.8))  # how much blood has gathered

        def reach(side: int) -> int:
            """How far the thread can hold on to the letter, as long as its edge is about level."""
            d = 0
            while d < 70 and (y := lowest(area, x + side * (d + 3))) is not None and abs(y - top) < 30:
                d += 3
            return d

        left, right = reach(-1), reach(1)

        def foot(end: float) -> float:
            """Where the end of the thread begins that moves with the drop."""
            return end + min(COLLAR, 0.5 * (top - end))

        def side(way: int, end: float) -> Outline:
            """One side of it. It leaves the letter along the letter's edge and bends until it hangs straight down."""
            wide = (right if way > 0 else left) - 2
            level, inner = lowest(area, x + way * wide), lowest(area, x + way * (wide - 6))
            bend = SCALE + 0.3 * max(wide - SCALE, 0)
            corner = level + (inner - level) / 6 * (wide - bend)
            down = min(0.9 * (wide - SCALE) + 6, (corner - foot(end)) * 0.4)
            points = [(wide - 6, level + 8), (wide, level), (bend, corner), (min(1.1 * SCALE, wide), corner - down), (min(1.07 * SCALE, wide), corner - 2 * down), (0.99 * SCALE, foot(end))]
            return [(x + way * d, y) for d, y in points], [1, 1, 0, 0, 1, 1]

        def outline(end: float) -> Outline:
            back, on = side(-1, end)
            return join(side(1, end), (back[::-1], on[::-1]))

        def dark(end: float) -> Outline:
            start = top - min(46, (top - end) * 0.4)
            ys = [start + (foot(end) - start) * k for k in (0, 0.12, 0.3, 0.65, 1)]
            thick = (0, 0.6 * SHADE, SHADE, SHADE, SHADE)
            right = [(x + 0.985 * SCALE, y) for y in ys]
            return join(edge(right), edge([(a - k * SCALE, y) for (a, y), k in zip(right, thick)][::-1]))

        def streak(end: float) -> Outline:
            start = top - 34
            length = max(start - end - 6, 0)
            return oval(x - 0.45 * SCALE, start - length * 0.42, 0.1 * SCALE * min(1, length / 60), length * 0.36)

        def bulb(end: float, time: float, part) -> Outline:
            points, on = part(simulation.hanging(time))
            return [(x + a, end + b) for a, b in points], on

        begin = round(rnd.uniform(0, 0.3), 3)
        out, end = round(begin + 0.12, 3), 0.92
        inside = (x, top + 20)
        short = top - 8
        stages = [((begin, out, end), short), ((out, end, 1.0), tip), ((end, 1.0, 1.0), tip)]

        def add(part: str, show) -> None:
            outlines = [show(where, stage) for stage, (_, where) in enumerate(stages)]
            points, on = outlines[0]
            shapes[part].add([inside] * len(points), on, [({"DRIP": region}, there) for (region, _), (there, _) in zip(stages, outlines)])

        gathered = [0.1 * simulation.period, full, 2.0 if drips_off else full]  # in the end the falling drops take over
        add("blood", lambda where, _: outline(where))
        add("shade", lambda where, _: dark(where))
        add("shine", lambda where, _: streak(where))
        for part, form in (("blood", around), ("shade", partial(shade, hangs=True)), ("shine", lambda half: light(half[HIDDEN:]))):
            hidden = drips_off and part in ("shade", "shine")

            def show(where: float, stage: int, form=form, hidden=hidden, part=part) -> Outline:
                points, on = bulb(where, gathered[stage], form)
                if drips_off and stage == 2:  # up into the thread, the falling drops take over
                    points = [(x, tip + 2 * COLLAR)] * len(points) if hidden else [(x + 0.9 * (a - x), b + 2 * COLLAR) for a, b in points]
                if part != "blood":  # not on the letter
                    points = [(a, min(b, top - 1)) for a, b in points]
                return points, on

            add(part + "end", show)
        if drips_off:
            place = (x, number)
    return shapes, place
