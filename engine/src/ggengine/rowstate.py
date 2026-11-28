"""The state of the right-of-way (backlog P-17): what is in the operator's own opening, not what changed in it.

Change detection compares each pixel with its own history, so a gravel pit, a scrap yard or a storage area that
has been under the line for years is that pixel's normal and is never raised. Measured on Fingrid's two lines on
28.11.2026: nothing new in the right-of-way in 2026, yet the orthophoto shows extraction, a scrap and material yard
and earthworks inside it. So every season the engine also looks at the state:

1. *Bare ground in the opening.* In the newest summer's Sentinel-2 median, the pixels of the span's corridor (the
   operator's right-of-way) with at least three clear observations whose vegetation index (NDVI) is under
   BARE_NDVI_MAX: no vegetation, where a right-of-way kept open should still be green.
2. *Farming is allowed under a line.* Pixels inside a field parcel valid that year are left out: a ploughed field
   is bare by design.
3. *A span is raised* when its bare ground is at least MIN_SHARE of the corridor's clear pixels and at least
   MIN_PX pixels (0.12 ha).

4. *Metal in the opening* (a second, independent source): in Sentinel-1's 10 m passes of the summer, each orbit on
   its own, the median VV of each corridor pixel against the median of the whole line's corridors in the same
   orbit; towers are left out (TOWER_M around each). Pixels BRIGHT_DB or more brighter are metal: vehicles,
   machines, scrap, roofs. A span is raised when on average over the orbits at least MIN_BRIGHT_PX pixels are.
   Measured on Fingrid's lines on 28.11.2026 (summer 2026): the scrap yard (S-HN-068, 27.8 pixels), the earthworks
   and storage (S-NR-041, 24.8) and the farm yard (S-HN-012, 10.8) were the spans above 10; a 1991 outbuilding
   inside the right-of-way (S-NR-062) came third by brightness. The threshold was set on these lines with the
   orthophoto as the reference, so it is not yet validated elsewhere.

What explains it is the operator's own consent (its work list, an input from its own box), not a municipal permit:
a soil extraction or a building permit near the line says the work is lawful, not that the operator agreed to it in
its own right-of-way, so permits are shown beside the finding and never explain it. Everything here is arithmetic
on arrays, deterministic and tested; the rasters are read in the command (cli.py).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

SOURCE = "sentinel-2-l2a:row-bare-ground"
LAYER = "structure"
BARE_NDVI_MAX = 0.25
MIN_CLEAR = 3
MIN_SHARE = 0.15
MIN_PX = 3


BRIGHT_SOURCE = "sentinel-1-grd:row-bright-objects"
BRIGHT_DB = 6.0
MIN_BRIGHT_PX = 10.0
TOWER_M = 25.0


def bright_pixels(vv_median: np.ndarray, corridor: np.ndarray, line_reference_db: float) -> int:
    """Corridor pixels of one orbit's summer median VV that are BRIGHT_DB or more above the line's corridor median."""
    with np.errstate(invalid="ignore"):
        return int((corridor & np.isfinite(vv_median) & (vv_median - line_reference_db >= BRIGHT_DB)).sum())


def bright_raised(per_orbit_px: list[int]) -> tuple[float, bool]:
    """The mean of the bright pixels over the orbits that saw the span, and whether the span is raised."""
    if not per_orbit_px:
        return 0.0, False
    m = float(np.mean(per_orbit_px))
    return m, m >= MIN_BRIGHT_PX


@dataclass(frozen=True)
class RowState:
    span_id: str
    clear_px: int  # corridor pixels with enough clear observations
    bare_px: int  # of them bare, outside fields
    bare: np.ndarray  # [h, w] bool: the bare pixels

    @property
    def share(self) -> float:
        return self.bare_px / self.clear_px if self.clear_px else 0.0

    @property
    def raised(self) -> bool:
        return self.clear_px > 0 and self.bare_px >= MIN_PX and self.share >= MIN_SHARE


def row_state(span_id: str, ndvi: np.ndarray, clear_count: np.ndarray, corridor: np.ndarray,
              fields: np.ndarray) -> RowState:
    """One span's bare ground in its corridor from the summer median's NDVI and clear-observation count."""
    seen = corridor & (clear_count >= MIN_CLEAR) & np.isfinite(ndvi)
    with np.errstate(invalid="ignore"):
        bare = seen & (ndvi < BARE_NDVI_MAX) & ~fields
    return RowState(span_id, int(seen.sum()), int(bare.sum()), bare)


def rarity(shares: list[float], share: float) -> float:
    """The share of the line's spans with at least this much bare ground in their opening: how unusual it is here.
    The state has no history to be compared with, so it is ranked against the other spans, and said so."""
    if not shares:
        return 1.0
    return sum(1 for s in shares if s >= share) / len(shares)


# Watching a known site every pass (the site watch). The summer's metal count says what is there; a person accepts it
# (or the summer stands for it); every free pass after that is compared with that accepted state.
WATCH_SOURCE = "sentinel-1-grd:row-metal-watch"
PERSIST_WINDOW = 4  # the latest passes of one orbit a pixel is judged over
PERSIST_NEED = 3  # of them bright for the pixel to be metal, not speckle
MIN_NEW_PX = 3  # persistent metal pixels more than the accepted state (300 m2 at 10 m) to raise the site again
MIN_WATCH_ORBITS = 2  # orbits that must see the growth at their newest pass


def bright_stack(vv: np.ndarray, corridor: np.ndarray, reference_db: np.ndarray) -> np.ndarray:
    """[passes, h, w] bool: corridor pixels BRIGHT_DB or more above the line's corridor median of the same pass
    (`reference_db`, one value a pass); NaN is never bright."""
    with np.errstate(invalid="ignore"):
        return corridor[None] & np.isfinite(vv) & (vv - reference_db[:, None, None] >= BRIGHT_DB)


def persistent(bright: np.ndarray, valid: np.ndarray, window: int = PERSIST_WINDOW,
               need: int = PERSIST_NEED) -> np.ndarray:
    """[passes, h, w] bool: a pixel is metal at a pass when it was bright on at least `need` of its latest `window`
    passes that had data (this one included). A speckle flash is one pass; a container stays."""
    out = np.zeros_like(bright)
    for i in range(bright.shape[0]):
        lo = max(0, i - window + 1)
        out[i] = (bright[lo:i + 1].sum(axis=0) >= need) & valid[i]
    return out


@dataclass(frozen=True)
class Watch:
    span_id: str
    accepted_px: float  # persistent metal in the accepted state (the median over its passes), per orbit averaged
    newest_px: float  # at the newest pass, averaged over the orbits that saw it
    orbits_grown: int  # orbits whose newest count is at least MIN_NEW_PX above their accepted state
    since: object | None  # the first pass of the current growth (all orbits), or None
    passes: int  # passes since then at which the growth held

    @property
    def raised(self) -> bool:
        return self.orbits_grown >= MIN_WATCH_ORBITS


def orbit_growth(counts: list[int], accepted: float, min_new: int = MIN_NEW_PX) -> list[bool]:
    """Per pass of one orbit: whether its persistent metal count is at least min_new above the accepted state."""
    return [c - accepted >= min_new for c in counts]
