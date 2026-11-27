"""The Sentinel-1 layer from the monthly mosaics (decisions T18 and P3): each pixel against its own normal.

A pixel is compared with itself, never with its neighbour or with the previous month:

1. *Normal.* For each pixel and calendar month, the median of that month over the baseline years.
2. *Spread.* For each pixel, how well its own earlier years predict a month: every baseline month against
   the median of the same calendar month in the other baseline years, pooled over the months, as a robust
   standard deviation (1.4826 times the median absolute deviation).
3. *Anomaly.* z = (value - normal) / spread for every month after the baseline.
4. *The area's own change cancels.* Month by month, the median z of the same kind of ground in the
   neighbouring spans is subtracted, so snow, frost and rain, which move the whole area, are not a change
   of the span. Like for like: the open right-of-way is compared with the right-of-way, the forest beside
   it with the forest beside it. Measured on the demo line on 27.11.2026: against the forest strip the
   unchanged right-of-way read up to one standard deviation too bright in February and August.
5. *Season-signed score.* A change does not look the same in every month or in both polarisations
   (measured the same night: felling beside the line lowers VH by about two standard deviations by May to
   July; clearing in the right-of-way raises VV from June on and leaves VH alone). So the months of VV and
   VH are summed with signed weights: the mean z where the Sentinel-2 summer rule saw change minus the mean
   z where it saw none, always learned with the evaluated span left out. The score is then scaled by the
   unchanged pixels of the other spans, so a pixel with no change scores about N(0, 1).

At 20 m and one mosaic a month the radar confirms a change, it does not raise one alone; the event's
score says how (events.py). Everything here is arithmetic on arrays, deterministic and tested; the rasters
are read in the command.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

S1_SOURCE = "sentinel-1-iw:monthly-mosaic-score"
SCORE_THRESHOLD = 2.5  # a pixel is flagged at this many standard deviations of the unchanged pixels
REFERENCE_SPANS = 60  # the neighbours on each side whose ground is the reference, about 20 km each way
MIN_LABELLED = 30  # pixels a month needs on each side before it gets a weight
MIN_SPREAD_DB = 0.25  # a floor for the spread, so a pixel that happened to repeat itself is not infinitely sure
MIN_BASELINE_YEARS = 2  # a calendar month needs this many baseline years to have a normal
MIN_MONTHS = 6  # a pixel needs this many evaluated months to get a score
MIN_VALID_SHARE = 0.5  # below this share of scored corridor pixels the span is unchecked


def seasonal_normal(stack: np.ndarray, calendar_month: np.ndarray, baseline: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The per-pixel normal of each calendar month and the per-pixel spread.

    stack: (T, H, W) in dB with NaN for no data; calendar_month: (T,) of 1..12; baseline: (T,) bool.
    Returns (normal (12, H, W), spread (H, W)); NaN where there are too few baseline years.
    """
    _, h, w = stack.shape
    normal = np.full((12, h, w), np.nan, dtype=np.float32)
    residuals = []
    with np.errstate(invalid="ignore", all="ignore"):
        for m in range(1, 13):
            idx = np.flatnonzero(baseline & (calendar_month == m))
            if len(idx) < MIN_BASELINE_YEARS:
                continue
            years = stack[idx]
            enough = np.isfinite(years).sum(axis=0) >= MIN_BASELINE_YEARS
            normal[m - 1] = np.where(enough, _nanmedian(years), np.nan)
            for k in range(len(idx)):
                others = np.delete(years, k, axis=0)
                residuals.append(years[k] - _nanmedian(others))
        if not residuals:
            return normal, np.full((h, w), np.nan, dtype=np.float32)
        res = np.stack(residuals)
        centre = _nanmedian(res)
        mad = _nanmedian(np.abs(res - centre))
        counted = np.isfinite(res).sum(axis=0)
    spread = np.where(counted >= 6, np.maximum(1.4826 * mad, MIN_SPREAD_DB), np.nan).astype(np.float32)
    return normal, spread


def _nanmedian(a: np.ndarray) -> np.ndarray:
    """The median over the first axis, NaN where every value is NaN (without numpy's warning)."""
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=RuntimeWarning)
        return np.nanmedian(a, axis=0)


def anomalies(stack: np.ndarray, calendar_month: np.ndarray, normal: np.ndarray, spread: np.ndarray) -> np.ndarray:
    """z (T, H, W) of every month in `stack` against the pixel's own normal and spread."""
    return ((stack - normal[calendar_month - 1]) / spread[None]).astype(np.float32)


def subtract_reference(z: np.ndarray, reference: np.ndarray) -> np.ndarray:
    """z (T, N) of a span's pixels minus the median of the reference pixels' z (T, R), month by month.

    A month whose reference has no data is NaN for the whole span: it was not checked.
    """
    if reference.shape[1] == 0:
        return np.full_like(z, np.nan)
    return z - _nanmedian(reference.T)[:, None]


def season_score(z: np.ndarray, weights: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The season-signed score of each pixel and the number of months it rests on.

    z: (T, N); weights: (T,), signed. The score is sum(w z) / sqrt(sum(w^2)) over the months the pixel
    has, so a pixel with no change scores about N(0, 1) whatever months it is missing.
    """
    ok = np.isfinite(z) & (weights[:, None] != 0)
    w = np.where(ok, weights[:, None], 0.0)
    norm = np.sqrt((w ** 2).sum(axis=0))
    months = ok.sum(axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        score = np.where(norm > 0, (w * np.where(ok, z, 0.0)).sum(axis=0) / norm, np.nan)
    score = np.where(months >= MIN_MONTHS, score, np.nan)
    return score, months


def month_weights(z_changed_sum: np.ndarray, n_changed: np.ndarray, z_stable_sum: np.ndarray,
                  n_stable: np.ndarray, min_pixels: int = MIN_LABELLED) -> np.ndarray:
    """Signed weights per evaluated month: the mean z where change was seen minus the mean z where none was.

    Each argument is (T,): the sum of z and the count of pixels, month by month. A month with too few
    pixels on either side gets no weight.
    """
    with np.errstate(invalid="ignore", divide="ignore"):
        w = z_changed_sum / n_changed - z_stable_sum / n_stable
    return np.where((n_changed >= min_pixels) & (n_stable >= min_pixels) & np.isfinite(w), w, 0.0)


def standardise(score: np.ndarray, unchanged: np.ndarray) -> np.ndarray:
    """The score in robust standard deviations of the unchanged pixels' scores; NaN when there are too few."""
    ref = unchanged[np.isfinite(unchanged)]
    if len(ref) < MIN_LABELLED:
        return np.full_like(score, np.nan, dtype=float)
    centre = float(np.median(ref))
    spread = 1.4826 * float(np.median(np.abs(ref - centre)))
    if spread <= 0:
        return np.full_like(score, np.nan, dtype=float)
    return (score - centre) / spread


@dataclass(frozen=True)
class ClassScores:
    """One kind of ground (the right-of-way, or the forest beside it) scored span by span."""

    scores: list[np.ndarray]  # per span: each pixel's score in standard deviations of unchanged ground
    weights: np.ndarray  # (F,) the weights learned from every span, for the report only
    changed: np.ndarray  # the scores of the pixels where Sentinel-2 saw change, each with its span left out
    unchanged: np.ndarray  # and of the pixels where it saw none


def score_class(z: np.ndarray, pixels: list[np.ndarray], changed: np.ndarray, stable: np.ndarray,
                window: int = REFERENCE_SPANS) -> ClassScores:
    """Scores one kind of ground along the line.

    z: (F, N) anomalies, F months of VV and VH, N raster pixels; pixels: per span, in line order, the flat
    indices of its pixels of this kind; changed, stable: (N,) where the Sentinel-2 rule saw change and where
    it saw unchanged vegetation. A span's own pixels are never part of its reference, its weights or the
    unchanged scores it is scaled by.
    """
    n, f = len(pixels), z.shape[0]
    corrected, lab_c, lab_s = [], [], []
    for i in range(n):
        near = [pixels[j] for j in range(max(0, i - window), min(n, i + window + 1)) if j != i]
        reference = z[:, np.concatenate(near)] if near else z[:, :0]
        corrected.append(subtract_reference(z[:, pixels[i]], reference))
        lab_c.append(changed[pixels[i]])
        lab_s.append(stable[pixels[i]])

    def sums(values: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        return np.nansum(values, axis=1), np.isfinite(values).sum(axis=1)

    per_span = [(*sums(corrected[i][:, lab_c[i]]), *sums(corrected[i][:, lab_s[i]])) for i in range(n)]
    total = [np.sum([row[k] for row in per_span], axis=0) if n else np.zeros(f) for k in range(4)]
    all_stable = np.concatenate([corrected[i][:, lab_s[i]] for i in range(n)], axis=1) if n else z[:, :0]
    owner = np.concatenate([np.full(int(lab_s[i].sum()), i) for i in range(n)]) if n else np.zeros(0, dtype=int)

    scores, out_changed, out_unchanged = [], [], []
    for i in range(n):
        w = month_weights(*(total[k] - per_span[i][k] for k in range(4)))
        if not w.any():
            scores.append(np.full(len(pixels[i]), np.nan))
            continue
        others, _ = season_score(all_stable[:, owner != i], w)
        own, _ = season_score(corrected[i], w)
        own = standardise(own, others)
        scores.append(own)
        out_changed.append(own[lab_c[i]])
        out_unchanged.append(own[lab_s[i]])

    def joined(parts: list[np.ndarray]) -> np.ndarray:
        values = np.concatenate(parts) if parts else np.zeros(0)
        return values[np.isfinite(values)]

    return ClassScores(scores, month_weights(*total), joined(out_changed), joined(out_unchanged))
