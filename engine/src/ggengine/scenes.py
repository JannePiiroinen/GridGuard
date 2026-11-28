"""The Sentinel-2 layer per clear scene (decision T40, P-14): every clear observation in the snow-free season is
compared as it arrives, against the same pixel in the same part of earlier summers.

The summer-to-summer pair (layers.py) sees a year's change once a year and is kept to measure the explanation
rate. Here every clear day counts:

1. *Clear ground only.* Per day the moisture index (NDMI, B8A and B11, 20 m) of pixels the scene classifier
   calls vegetation or not-vegetated ground; cloud, shadow, snow and water are missing, never zero.
2. *The pixel's own normal for the time of year.* The season is cut into half months (1 May to 31 October);
   a pixel's normal for a half month is the median over its earlier summers (at least MIN_EARLIER_YEARS of
   them) of its median in that half month and the ones on each side. A pixel is compared with itself, never
   with its neighbour or its previous day.
3. *The day's own level cancels.* Per day, the median deviation of like-for-like ground over the whole line
   (the right-of-way with the right-of-way, the strip beside it with the strip) is subtracted, so a dry
   summer or a wet day, which move the whole area, is not a change of a span (measured in the night
   explorations: the summer of 2023 alone raised 109 spans with the summer-pair rule).
4. *How far is far.* z = deviation / the pixel's robust spread (1.4826 times the median absolute deviation)
   over the other evaluated summers, never the summer being judged.
5. *A change lasts.* A pixel is changed when its moisture index falls at least K_SPREADS spreads and
   MIN_DROP below its normal and stays there: the later clear observations of the season confirm it (at least
   MIN_AFTER of them, their median low, LOW_SHARE of all from the first low one on low). A felling or a
   clearing stays low; a cloud shadow, haze or a bad day does not (measured on the demo line on 28.11.2026:
   two consecutive low observations alone raised 90 to 105 of the 131 spans' strips every summer). The first
   low observation is when it was seen.
6. *To spans.* A span part (the corridor, the strip beside it) is in alarm when changed pixels form a patch of
   at least MIN_PATCH_PX (0.12 ha) inside it; the earliest pixel of the kept patches says since when.

Outside the season Sentinel-2 cannot compare the ground and says so: a span with no clear observation in the
last LOOK_DAYS is unchecked for this layer, never quiet. Everything here is arithmetic on arrays, deterministic
and tested; the rasters are read in the command (cli.py).
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass
from datetime import date

import numpy as np
from scipy import ndimage

SOURCE = "sentinel-2-l2a:per-scene"  # per span, the corridor: changed pixels and since when
SOURCE_BESIDE = "sentinel-2-l2a:per-scene-beside"

SEASON_MONTHS = (5, 6, 7, 8, 9, 10)
MIN_EARLIER_YEARS = 4
K_SPREADS = 4.0
MIN_DROP = 0.12  # NDMI: as large in absolute terms as the summer rule asks
MIN_SPREAD = 0.02
MIN_PATCH_PX = 3  # 0.12 ha at 20 m, as the summer rule
LOOK_DAYS = 30
# How often a strip beside the corridor shows a lasting change in a summer, measured on Fingrid's two lines in the
# summers 2023-2025 (10, 14 and 11 of 167 strips; felling, fields and construction included, nothing explained
# away): the p of an event the strip raises. Measured on 28.11.2026.
BESIDE_LASTING_PER_STRIP_YEAR = round((10 + 14 + 11) / 3 / 167, 4)


def _nanmedian(a: np.ndarray, axis) -> np.ndarray:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nanmedian(a, axis=axis)


def half_month(d: date) -> int | None:
    """0 for 1-15 May up to 11 for 16-31 October; None outside the season."""
    if d.month not in SEASON_MONTHS:
        return None
    return (d.month - SEASON_MONTHS[0]) * 2 + (1 if d.day > 15 else 0)


N_BINS = 2 * len(SEASON_MONTHS)


def bin_medians(stack: np.ndarray, days: list[date], years: list[int]) -> np.ndarray:
    """[years, bins, h, w]: each pixel's median clear value per year and half month (NaN when none)."""
    out = np.full((len(years), N_BINS) + stack.shape[1:], np.nan, dtype=np.float32)
    keys = [(d.year, half_month(d)) for d in days]
    for yi, y in enumerate(years):
        for b in range(N_BINS):
            rows = [i for i, k in enumerate(keys) if k == (y, b)]
            if rows:
                out[yi, b] = _nanmedian(stack[rows], axis=0)
    return out


def own_normals(medians: np.ndarray, years: list[int], min_years: int = MIN_EARLIER_YEARS) -> np.ndarray:
    """[years, bins, h, w]: the normal for each year and half month from the pixel's EARLIER years only: per earlier
    year the median of the half month and its neighbours, then the median over those years; NaN with fewer than
    min_years earlier years that have a value."""
    out = np.full_like(medians, np.nan)
    for yi in range(len(years)):
        if yi < min_years:
            continue
        for b in range(N_BINS):
            lo, hi = max(0, b - 1), min(N_BINS, b + 2)
            per_year = _nanmedian(medians[:yi, lo:hi], axis=1)  # [earlier years, h, w]
            n = np.isfinite(per_year).sum(axis=0)
            out[yi, b] = np.where(n >= min_years, _nanmedian(per_year, axis=0), np.nan)
    return out


def deviations(stack: np.ndarray, days: list[date], normals: np.ndarray, years: list[int]) -> np.ndarray:
    """[days, h, w]: each clear value minus its normal for that year and half month."""
    out = np.full_like(stack, np.nan)
    yidx = {y: i for i, y in enumerate(years)}
    for i, d in enumerate(days):
        b = half_month(d)
        if b is None or d.year not in yidx:
            continue
        out[i] = stack[i] - normals[yidx[d.year], b]
    return out


def day_levels(values: list[np.ndarray], classes: list[np.ndarray], n_classes: int) -> np.ndarray:
    """[days, classes]: per day the median over every tile's pixels of each class (class -1 is ignored).
    `values` are the tiles' [days, h, w] arrays on a shared day axis, `classes` their [h, w] class maps."""
    n_days = values[0].shape[0]
    out = np.full((n_days, n_classes), np.nan)
    for c in range(n_classes):
        cols = [v[:, cl == c] for v, cl in zip(values, classes) if (cl == c).any()]
        if cols:
            out[:, c] = _nanmedian(np.concatenate(cols, axis=1), axis=1)
    return out


def subtract_levels(values: np.ndarray, classes: np.ndarray, levels: np.ndarray) -> np.ndarray:
    """One tile's [days, h, w] minus its pixels' class level of each day; class -1 becomes NaN."""
    out = np.full_like(values, np.nan)
    for c in range(levels.shape[1]):
        m = classes == c
        out[:, m] = values[:, m] - levels[:, c][:, None]
    return out


def spreads(dev: np.ndarray, days: list[date], judged: int, floor: float = MIN_SPREAD) -> np.ndarray:
    """[h, w]: the robust spread of the deviations in every summer except the judged one."""
    rows = [i for i, d in enumerate(days) if d.year != judged]
    sub = dev[rows]
    med = _nanmedian(sub, axis=0)
    mad = _nanmedian(np.abs(sub - med), axis=0)
    n = np.isfinite(sub).sum(axis=0)
    return np.where(n >= 5, np.maximum(1.4826 * mad, floor), np.nan)


def first_change(dev: np.ndarray, spread: np.ndarray, rows: list[int], k: float = K_SPREADS,
                 min_drop: float = MIN_DROP) -> np.ndarray:
    """[h, w]: per pixel, the index (into the day axis) of the first of two consecutive clear observations among
    `rows` (in time order) that are both a drop of at least k spreads and min_drop; -1 where none."""
    h, w = dev.shape[1:]
    out = np.full((h, w), -1, dtype=int)
    prev_low = np.zeros((h, w), dtype=bool)
    prev_idx = np.full((h, w), -1, dtype=int)
    with np.errstate(invalid="ignore"):
        for i in rows:
            d = dev[i]
            clear = np.isfinite(d)
            low = clear & (d <= -min_drop) & (d <= -k * spread)
            hit = low & prev_low & (out < 0)
            out[hit] = prev_idx[hit]
            prev_low = np.where(clear, low, prev_low)  # a cloudy day keeps the last clear verdict
            prev_idx = np.where(clear & low, i, np.where(clear, -1, prev_idx))
    return out


MIN_AFTER = 2  # clear observations after the first low one that must confirm it
LOW_SHARE = 0.6  # of the observations from the first low one on that must be low


def lasting_change(dev: np.ndarray, spread: np.ndarray, rows: list[int], k: float = K_SPREADS,
                   min_drop: float = MIN_DROP, min_after: int = MIN_AFTER, low_share: float = LOW_SHARE) -> np.ndarray:
    """[h, w]: per pixel, the index of the first low observation among `rows` (in time order) after which the drop
    lasts: at least min_after later clear observations, their median low, and at least low_share of all from it
    on low. A felling or a clearing stays low for the rest of the season; a cloud shadow, haze or one bad day
    does not. -1 where none."""
    h, w = dev.shape[1:]
    out = np.full((h, w), -1, dtype=int)
    rows = list(rows)
    if not rows:
        return out
    sub = dev[rows]  # [n, h, w]
    with np.errstate(invalid="ignore"):
        limit = np.maximum(min_drop, k * spread)
        low = sub <= -limit
        clear = np.isfinite(sub)
        for j in range(len(rows) - 1):
            cand = low[j] & (out < 0)
            if not cand.any():
                continue
            after = sub[j + 1:]
            n_after = np.isfinite(after).sum(axis=0)
            med_after = _nanmedian(after, axis=0)
            n_from = clear[j:].sum(axis=0)
            share = low[j:].sum(axis=0) / np.maximum(n_from, 1)
            ok = cand & (n_after >= min_after) & (med_after <= -limit) & (share >= low_share)
            out[ok] = rows[j]
    return out


@dataclass(frozen=True)
class PartChange:
    changed_px: np.ndarray  # [h, w] bool: the kept changed pixels in the part
    first_seen_idx: int | None  # the earliest day index among them
    last_clear_idx: int | None  # the newest day index with a clear observation in the part


def part_change(first: np.ndarray, part: np.ndarray, zone: np.ndarray, clear_any: np.ndarray, rows: list[int],
                min_px: int = MIN_PATCH_PX) -> PartChange:
    """The changed pixels of one span part among `rows`: 8-neighbour patches of first-change pixels counted inside
    the span's zone, at least min_px, inside the part."""
    seen = np.isin(first, rows) & zone
    labels, n = ndimage.label(seen, structure=np.ones((3, 3), dtype=int))
    keep = np.zeros_like(seen)
    if n:
        sizes = ndimage.sum(np.ones_like(labels), labels, index=np.arange(1, n + 1))
        ok = np.zeros(n + 1, dtype=bool)
        ok[1:] = sizes >= min_px
        keep = ok[labels]
    changed = keep & part
    idx = first[changed]
    clear_rows = [i for i in rows if clear_any[i]]
    return PartChange(changed, int(idx.min()) if idx.size else None, max(clear_rows) if clear_rows else None)
