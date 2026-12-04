"""Slowly falling snow that settles on the figure and piles up under her feet.

Pure logic, no Qt: the Stage feeds it the figure size, an alpha sampler of the current frame and the foot line,
and paints what it returns. Coordinates are logical px inside the figure rect (0,0 = its top-left corner).

- A flake that comes down from clear air onto an opaque pixel has hit a top surface (head, shoulders, scarf,
  a hand) and may stick there. Flakes that fall in front of the body without such a hit just keep falling.
- A stuck flake stays while the pixel under it is still the top of something. When she moves away it falls
  again (snow slides off); otherwise it melts after a while, so the cover reaches a steady state.
- Flakes that reach the foot line raise a small drift there, highest in the middle, capped.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

SPAWN_PER_SEC = 3.0        # new flakes per second at scale 1
FALL_SPEED = (14.0, 30.0)  # px/s at scale 1: slow, calm snowfall
SWAY = (4.0, 12.0)         # px amplitude of the side-to-side drift
STICK_CHANCE = 0.75        # a hit on a top surface sticks this often; the rest slide past
MAX_STUCK = 220
STUCK_LIFE = (90.0, 240.0) # seconds before a stuck flake melts
MELT_FADE = 6.0            # seconds of fading at the end of that life
DRIFT_MAX = 20.0           # px at scale 1: drift height under the feet (in the middle)
DRIFT_GROWTH = 0.45        # px added to a drift column by one flake
OPAQUE = 140               # alpha above this is "solid"
CLEAR = 60                 # alpha below this is "air"


@dataclass
class Flake:
    x: float
    y: float
    vy: float
    r: float
    a: float
    phase: float
    sway: float
    clear: bool = True     # was in clear air on the previous step: a hit now is a landing from above
    x0: float = field(default=0.0)

    def __post_init__(self):
        self.x0 = self.x


@dataclass
class Stuck:
    x: float
    y: float
    r: float
    a: float
    life: float
    age: float = 0.0

    def opacity(self) -> float:
        left = self.life - self.age
        return self.a * max(0.0, min(1.0, left / MELT_FADE))


class SnowField:
    def __init__(self, width: float, height: float, scale: float = 1.0, rand=random.random):
        self.rand = rand
        self.flakes: list[Flake] = []
        self.stuck: list[Stuck] = []
        self.t = 0.0
        self.version = 0       # bumped whenever the stuck snow changes, so a painter can cache that layer
        self._spawn_debt = 0.0
        self.resize(width, height, scale)

    def resize(self, width: float, height: float, scale: float = 1.0) -> None:
        self.w, self.h, self.scale = float(width), float(height), float(scale)
        self.cols = max(1, int(self.w // 2))
        self.drift = [0.0] * self.cols
        self.flakes.clear()
        self.stuck.clear()
        self.version = getattr(self, "version", 0) + 1

    def _between(self, lo_hi) -> float:
        lo, hi = lo_hi
        return lo + (hi - lo) * self.rand()

    def _spawn(self, y: float | None = None) -> Flake:
        s = self.scale
        return Flake(
            x=self.rand() * self.w,
            y=-4.0 if y is None else y,
            vy=self._between(FALL_SPEED) * s,
            r=(0.9 + 1.5 * self.rand()) * s,
            a=0.55 + 0.4 * self.rand(),
            phase=self.rand() * math.tau,
            sway=self._between(SWAY) * s,
        )

    def drift_cap(self, col: int) -> float:
        """Drift is a mound: full height in the middle, thin at the sides."""
        u = (col + 0.5) / self.cols * 2 - 1
        return DRIFT_MAX * self.scale * max(0.08, math.exp(-(u / 0.45) ** 2))

    def drift_at(self, x: float) -> float:
        return self.drift[min(self.cols - 1, max(0, int(x // 2)))]

    def _settle_drift(self, x: float) -> bool:
        """Add one flake to the drift; False once the drift there is already at its cap."""
        c = min(self.cols - 1, max(0, int(x // 2)))
        grew = False
        for dc, k in ((0, 1.0), (-1, 0.5), (1, 0.5), (-2, 0.2), (2, 0.2)):
            i = c + dc
            if 0 <= i < self.cols:
                new = min(self.drift_cap(i), self.drift[i] + DRIFT_GROWTH * self.scale * k)
                grew = grew or new > self.drift[i]
                self.drift[i] = new
        return grew

    def _flat(self, alpha_at, x: float, y: float) -> bool:
        """A top surface, not a side edge: solid just below on both sides, so snow can rest on it."""
        d = 2.5 * self.scale
        return alpha_at(x - d, y + d) > OPAQUE and alpha_at(x + d, y + d) > OPAQUE

    def step(self, dt: float, alpha_at, floor_y: float | None = None) -> None:
        """Advance by dt seconds. alpha_at(x, y) -> 0..255 samples the current frame (0 outside it)."""
        dt = min(dt, 0.1)  # after a stall, do not teleport flakes through the figure
        self.t += dt
        floor = self.h if floor_y is None else floor_y

        self._spawn_debt += SPAWN_PER_SEC * dt * (self.w / 190.0)
        while self._spawn_debt >= 1:
            self._spawn_debt -= 1
            self.flakes.append(self._spawn())

        keep: list[Flake] = []
        for f in self.flakes:
            f.y += f.vy * dt
            f.x = f.x0 + math.sin(self.t * 0.9 + f.phase) * f.sway
            if f.y >= floor - self.drift_at(f.x):
                if self._settle_drift(f.x):
                    self.version += 1
                continue
            if f.y > self.h + 4 or f.x < -8 or f.x > self.w + 8:
                continue
            a = alpha_at(f.x, f.y)
            if (a > OPAQUE and f.clear and len(self.stuck) < MAX_STUCK and self.rand() < STICK_CHANCE
                    and self._flat(alpha_at, f.x, f.y)):
                self.version += 1
                self.stuck.append(Stuck(f.x, f.y - f.r * 0.3, f.r * 1.5, min(1.0, f.a + 0.25),
                                        self._between(STUCK_LIFE)))
                continue
            f.clear = a < CLEAR
            keep.append(f)
        self.flakes = keep

        still: list[Stuck] = []
        for s in self.stuck:
            s.age += dt
            if s.age >= s.life:
                continue  # melted
            on_top = alpha_at(s.x, s.y + s.r * 0.5) > CLEAR and alpha_at(s.x, s.y - 3 * self.scale - s.r) < OPAQUE
            if on_top:
                still.append(s)
            else:  # the surface moved away under it: it falls again
                f = self._spawn(y=s.y)
                f.x = f.x0 = s.x
                f.phase = -self.t * 0.9  # zero sway offset right now: it slides off from where it lay
                f.clear = False
                self.flakes.append(f)
        if len(still) != len(self.stuck):
            self.version += 1
        self.stuck = still
