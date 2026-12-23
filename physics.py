# /// script
# requires-python = ">=3.12,<3.15"
# dependencies = ["numpy==2.3.5", "numba==0.63.1"]
# ///
"""Simulates how blood drips and writes drop.json, which build.py turns into outlines: uv run physics.py

The liquid is cut into thin slices, each with a fixed volume, that move along the vertical. Gravity pulls them, surface
tension wants as little surface as possible, and viscosity slows down stretching. That is the model of a dripping faucet
by Fuchikami, Ishioka and Kiyono (1999), the slender-jet equations of Eggers and Dupont in Lagrangian form.

Units are millimeters, milliseconds and milligrams.
"""

import json
import math
from pathlib import Path

import numpy as np
from numba import njit

DENSITY = 1.06  # whole blood at body temperature
VISCOSITY = 0.004
TENSION = 0.056
GRAVITY = 0.00981
THREAD = 1.0  # radius of the thread that the drops hang from
FLOW = 0.04  # what runs down through it
PINCH = 0.03  # a neck thinner than this breaks
FALL = 75.0  # how far to follow a drop


@njit(cache=True)
def advance(z, v, vol, hangs, flow, duration):
    """Moves the borders of the slices. The first slice hangs from the thread, or the body is free at both ends.

    Mass, and with it the forces, are those of Lagrange's equations for the energies of the slices. A slice that gets
    longer gets thinner, so its liquid also moves sideways. That energy is what the slender-jet equations leave out, and
    round drops need it. It ties neighbouring borders together, which makes the masses a tridiagonal matrix.
    """
    n = len(vol)
    force, mass, tie = np.empty(n + 1), np.empty(n + 1), np.empty(n)
    c, r, dc, dr = np.empty(n + 2), np.empty(n + 2), np.empty(n + 2), np.empty(n + 2)
    upper, solved = np.empty(n + 1), np.empty(n + 1)
    first = 1 if hangs else 0
    left = duration
    while left > 0:
        for j in range(n):
            c[j + 1] = (z[j] + z[j + 1]) / 2
            r[j + 1] = math.sqrt(vol[j] / (math.pi * (z[j + 1] - z[j])))
        c[0], r[0], c[n + 1], r[n + 1] = z[0], THREAD if hangs else 0.0, z[n], 0.0
        dc[:] = 0
        dr[:] = 0
        fastest = 1.0
        for k in range(n + 1):  # the surface between two slices is a piece of a cone
            a, b = c[k + 1] - c[k], r[k + 1] - r[k]
            s, w = math.sqrt(a * a + b * b), r[k] + r[k + 1]
            dc[k] -= w * a / s
            dc[k + 1] += w * a / s
            dr[k] += s - w * b / s
            dr[k + 1] += s + w * b / s
            thin = min(max(r[k], 1e-3), max(r[k + 1], 1e-3))
            fastest = max(fastest, 8 * TENSION / (DENSITY * max(thin, 0.02) ** 2 * a * s))
        step = min(left, 0.2 / math.sqrt(fastest))
        left -= step
        if hangs:
            vol[0] += flow * step

        force[:] = 0
        mass[:] = 0
        force[0] -= math.pi * TENSION * dc[0]
        force[n] -= math.pi * TENSION * dc[n + 1]
        for j in range(n):
            length, stretch, radius = z[j + 1] - z[j], v[j + 1] - v[j], r[j + 1]
            tie[j] = DENSITY * vol[j] * radius**2 / (8 * length**2)
            outward = math.pi * TENSION * dr[j + 1] * radius / (2 * length) + 1.5 * tie[j] * stretch**2 / length
            outward -= 3 * math.pi * VISCOSITY * radius**2 * stretch / length
            half = math.pi * TENSION * dc[j + 1] / 2
            weight = DENSITY * vol[j] / 2
            force[j] += weight * GRAVITY - half - outward
            force[j + 1] += weight * GRAVITY - half + outward
            mass[j] += weight + tie[j]
            mass[j + 1] += weight + tie[j]

        for j in range(first, n + 1):  # solve mass * acceleration = force
            below = -tie[j - 1] if j > first else 0.0
            pivot = mass[j] - (below * upper[j - 1] if j > first else 0.0)
            upper[j] = (-tie[j] if j < n else 0.0) / pivot
            solved[j] = (force[j] - (below * solved[j - 1] if j > first else 0.0)) / pivot
        for j in range(n - 1, first - 1, -1):
            solved[j] -= upper[j] * solved[j + 1]
        for j in range(first, n + 1):
            v[j] += step * solved[j]
        for j in range(first, n + 1):
            z[j] += step * v[j]


class Body:
    def __init__(self, z, v, vol, hangs):
        self.z, self.v, self.vol, self.hangs = z, v, vol, hangs

    def radius(self):
        return np.sqrt(self.vol / (np.pi * np.diff(self.z)))

    def advance(self, duration, flow=FLOW):
        advance(self.z, self.v, self.vol, self.hangs, flow, duration)
        self.divide()

    def divide(self):
        """Keeps the slices thin where the shape changes quickly and few elsewhere."""
        length, r = np.diff(self.z), self.radius()
        fine = np.clip(0.12 * r, 0.02, 0.09)
        for j in np.flatnonzero(length > 2 * fine)[::-1]:
            self.z = np.insert(self.z, j + 1, (self.z[j] + self.z[j + 1]) / 2)
            self.v = np.insert(self.v, j + 1, (self.v[j] + self.v[j + 1]) / 2)
            self.vol = np.insert(self.vol, j + 1, self.vol[j] / 2)
            self.vol[j] /= 2
        length, r = np.diff(self.z), self.radius()
        fine = np.clip(0.12 * r, 0.02, 0.09)
        small = np.flatnonzero(length[1:-2] < 0.35 * fine[1:-2]) + 1
        if len(small) and len(self.vol) > 12:
            j = small[0]
            self.vol[j] += self.vol[j + 1]
            self.z, self.v, self.vol = np.delete(self.z, j + 1), np.delete(self.v, j + 1), np.delete(self.vol, j + 1)

    def neck(self):
        """The thinnest place between two thicker ones."""
        r = self.radius()
        if len(r) < 12:
            return None
        lows = [j for j in range(4, len(r) - 4) if r[j] < PINCH and r[j] == r[max(0, j - 4) : j + 5].min() and r[j + 1 :].max() > 3 * r[j] and (self.hangs or r[:j].max() > 3 * r[j])]
        return min(lows, key=lambda j: r[j]) if lows else None

    def split(self, j):
        below = Body(self.z[j + 1 :].copy(), self.v[j + 1 :].copy(), self.vol[j + 1 :].copy(), False)
        return Body(self.z[: j + 1].copy(), self.v[: j + 1].copy(), self.vol[:j].copy(), self.hangs), below


def sphere(radius, stretch=1.0, n=60):
    z = radius * np.linspace(-1, 1, n + 1)
    vol = np.diff(np.pi * (radius**2 * z - z**3 / 3))
    return Body(z * stretch, np.zeros(n + 1), vol, False)


def check():
    """The model against two things that are known about drops."""
    radius = 1.74
    drop, sizes = sphere(radius, 1.08), []
    for _ in range(3000):
        drop.advance(0.04, 0)
        sizes.append(drop.z[-1] - drop.z[0])
    sizes = np.array(sizes) - np.mean(sizes)
    turns = np.flatnonzero((sizes[1:] < 0) != (sizes[:-1] < 0))
    period = 2 * np.mean(np.diff(turns)) * 0.04
    rayleigh = 2 * np.pi / math.sqrt(8 * TENSION / (DENSITY * radius**3))
    print(f"a free drop of {2 * radius:.2f} mm wobbles every {period:.1f} ms, Rayleigh (1879) says {rayleigh:.1f} ms")


def outline(body, points=33):
    """The edge from top to bottom as (height, radius), evenly spaced along the edge."""
    z = np.concatenate([[body.z[0]], (body.z[:-1] + body.z[1:]) / 2, [body.z[-1]]])
    r = np.concatenate([[THREAD if body.hangs else 0], body.radius(), [0]])
    along = np.concatenate([[0], np.cumsum(np.hypot(np.diff(z), np.diff(r)))])
    at = np.linspace(0, along[-1], points)
    return [np.interp(at, along, z).round(3).tolist(), np.interp(at, along, r).round(3).tolist()]


def main():
    check()
    n = 24
    z = THREAD * np.linspace(0, 1, n + 1)
    hanging = Body(z, np.zeros(n + 1), np.diff(np.pi * (THREAD**2 * z - z**3 / 3)), True)
    time, pinches, falling = 0.0, [], None
    record = {"hanging": [], "falling": []}
    while len(pinches) < 3:
        # from one drop to the next, the second time, when it has settled
        since = time - pinches[-1] if pinches else 0
        # what moves quickly needs more frames than what fills up slowly
        if len(pinches) == 2 and (since < 110 or since > 600 or since % 5 == 0):
            record["hanging"].append([round(since, 2), *outline(hanging)])
            if falling and falling.z[-1] < FALL:
                record["falling"].append([round(since, 2), *outline(falling)])
        for _ in range(5):
            hanging.advance(0.05)
            if falling:
                falling.advance(0.05, 0)
        time += 0.25
        if (j := hanging.neck()) is not None:
            hanging, below = hanging.split(j)
            if below.vol.sum() > 1:  # what tears off right after it is far too small to see
                pinches.append(time)
                falling = below
                print(f"{time:7.1f} ms: a drop of {below.vol.sum():.1f} mm3 tears off")
    record["period"] = round(pinches[2] - pinches[1], 2)
    print(f"one every {record['period']} ms")
    Path(__file__).with_name("drop.json").write_text(json.dumps(record, separators=(",", ":")))


if __name__ == "__main__":
    main()
