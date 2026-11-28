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
