"""The Sentinel-1 layer per overpass (decision T40): every free pass is compared as it arrives.

Continuous monitoring does not mean that every change shows on the next pass. It means that every pass adds
evidence, and a change is reported once the evidence of consecutive passes from more than one direction is
strong enough. A large change crosses the line in a few passes; a small one takes longer; noise does not
accumulate, because a pass that looks normal takes evidence away. Everything here is arithmetic on arrays,
deterministic and tested; the rasters are read in the command (cli.py).

Per relative orbit, so each pixel is always compared with itself seen from the same geometry:

1. *Speckle.* VV and VH in dB are averaged over 3 x 3 pixels in linear power.
2. *The area's own change cancels.* Per pass, the median of the same kind of ground over the whole line
   (the right-of-way with the right-of-way, the strip beside it with the strip) is subtracted, so snow, rain,
   frost and the season, which move the whole area, are not a change of a span. With more lines in the same
   pass the reference grows towards the whole grid without any change here.
3. *Each pixel against itself a year earlier.* Each pass minus the median of the same pixel on the same
   orbit in the same ground state a year earlier (within a month either side): what is new since the same
   season last year. The season cancels, and so do the slow growth of a right-of-way and a clearing older
   than a year, which a fixed normal of several years would keep raising (measured on the demo line on
   28.11.2026: with a fixed three-year normal nearly every span was in alarm within two months). Its robust
   spread (1.4826 times the median absolute deviation) over the baseline passes gives z.
4. *Per span and pass.* The mean z of the span's corridor pixels, standardised again by the span's own
   baseline passes in the same ground state, so it reads about N(0, 1) on a span where nothing changed.
5. *What a pass adds.* Consecutive passes of a span are alike (its ground wanders slowly), so each pass is
   reduced to what the previous one did not already say (prewhitening with the lag-1 correlation measured on
   the baseline passes, separately for six-day and twelve-day gaps).
6. *Evidence that accumulates.* A two-sided CUSUM per span, orbit and polarisation: each pass adds its
   standardised value minus a drift, a normal pass takes evidence away, and the orbit is in alarm when the
   sum reaches the threshold. A change may make the ground brighter or darker depending on the season and
   the polarisation; either way counts.
7. *Two directions agree.* A span is reported when at least two relative orbits are in alarm at the same
   time: two independent looks from different geometries, so the noise of one orbit cannot raise it alone.

The ground state of a pass comes from the weather of its days (overpass_fetch.py): frozen when the day's
maximum temperature was at most 0 C on the day and the two days before; wet snow when there was snow on the
ground and the maximum was above 0 C; thawed otherwise. A morning pass is judged by the days before it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import numpy as np
from scipy import ndimage

SOURCE = "sentinel-1-grd:per-pass"  # per span, the corridor: where the evidence stands after the newest pass
SOURCE_BESIDE = "sentinel-1-grd:per-pass-beside"  # the same for the strip beside the corridor

STATES = ("thawed", "frozen", "wet_snow")
FILTER_PX = 3
MIN_SPREAD_DB = 0.3  # a pixel that happened to repeat itself is not infinitely sure
MIN_SPAN_SPREAD = 0.05
MIN_BASELINE = 5  # passes a pixel (or a span) needs in a ground state to have a normal in it
MIN_VALID_SHARE = 0.5  # of a span's corridor pixels with a z on a pass, or the pass does not count for the span
DRIFT = 1.0  # the CUSUM's allowance: a pass must be more than one spread off to add evidence
THRESHOLD = 10.0  # the CUSUM's alarm level per orbit, chosen on the demo line (see QUIET_ALARMS_PER_SPAN_YEAR)
MIN_ORBITS = 2  # orbits in alarm at the same time for a span to be reported
MORNING_UTC_HOUR = 12
# Measured on the demo line (gg-layers s1-pass, 28.11.2026; 800 passes from 1.9.2022, evaluated 1.9.2025 to
# 26.11.2026, 1.23 years): the share of span parts with no Sentinel-2 change in 2024-25 or 2025-26 that the
# rule (DRIFT, THRESHOLD, MIN_ORBITS above) raised, per part and year. Beside the corridor 1 of 64 (it found
# 9 of the 39 strips where Sentinel-2 saw change); in the corridor 4 of 54 (16 of 73). An alarm the radar
# raises alone gets this as its probability: how often the rule raises a part where nothing was seen.
QUIET_ALARMS_PER_SPAN_YEAR = {"beside": round(1 / 64 / 1.23, 4), "corridor": round(4 / 54 / 1.23, 4)}


def ground_state(t: datetime, weather: dict[str, tuple[float, float]]) -> str | None:
    """The ground state at a pass from the days' (max temperature C, max snow depth m), or None if unknown."""
    last = t.date() - timedelta(days=1) if t.hour < MORNING_UTC_HOUR else t.date()
    days = [(last - timedelta(days=k)).isoformat() for k in (2, 1, 0)]
    if any(d not in weather for d in days):
        return None
    tmax = [weather[d][0] for d in days]
    snow = weather[days[-1]][1]
    if max(tmax) <= 0.0:
        return "frozen"
    if snow > 0.0 and tmax[-1] > 0.0:
        return "wet_snow"
    return "thawed"


def box_filter_db(stack: np.ndarray, k: int = FILTER_PX) -> np.ndarray:
    """[n, h, w] dB to the k x k mean in linear power, in dB; NaN stays NaN, and a window needs half its pixels."""
    lin = np.power(10.0, stack / 10.0)
    valid = np.isfinite(lin)
    lin = np.where(valid, lin, 0.0)
    size = (1, k, k)
    s = ndimage.uniform_filter(lin, size=size, mode="constant")
    c = ndimage.uniform_filter(valid.astype(float), size=size, mode="constant")
    with np.errstate(invalid="ignore", divide="ignore"):
        out = 10.0 * np.log10(s / c)
    out[(c < 0.5) | ~valid] = np.nan
    return out


def subtract_reference(values: np.ndarray, classes: np.ndarray) -> np.ndarray:
    """[n, p] minus, per pass and per class of ground, the median of that class's pixels in the same pass."""
    out = np.full_like(values, np.nan)
    for c in np.unique(classes):
        cols = classes == c
        with np.errstate(all="ignore"):
            ref = _nanmedian(values[:, cols], axis=1)
        out[:, cols] = values[:, cols] - ref[:, None]
    return out


def _nanmedian(a: np.ndarray, axis: int) -> np.ndarray:
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nanmedian(a, axis=axis)


def normals(residual: np.ndarray, states: np.ndarray, baseline: np.ndarray, floor: float = MIN_SPREAD_DB,
            min_n: int = MIN_BASELINE) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Per ground state: (median, spread) over the baseline passes in that state, per column; NaN without enough."""
    out = {}
    for s in STATES:
        rows = baseline & (states == s)
        sub = residual[rows]
        n = np.isfinite(sub).sum(axis=0)
        med = _nanmedian(sub, axis=0) if rows.any() else np.full(residual.shape[1], np.nan)
        mad = _nanmedian(np.abs(sub - med), axis=0) if rows.any() else np.full(residual.shape[1], np.nan)
        spread = np.maximum(1.4826 * mad, floor)
        med = np.where(n >= min_n, med, np.nan)
        out[s] = (med, np.where(n >= min_n, spread, np.nan))
    return out


def pass_keys(times: list[datetime], states: np.ndarray) -> np.ndarray:
    """The normal each pass is judged against: a thawed pass by its calendar month (the ground of one span
    turns and drops its leaves on its own schedule), frozen and wet snow by the state alone."""
    return np.array([f"thawed-{t.month:02d}" if s == "thawed" else str(s) for t, s in zip(times, states)])


def seasonal_normals(residual: np.ndarray, times: list[datetime], states: np.ndarray, baseline: np.ndarray,
                     floor: float = MIN_SPREAD_DB, min_n: int = MIN_BASELINE) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Per pass key: (median, spread) per column over the baseline passes. A thawed month's median pools the
    baseline's thawed passes of that month and the months on each side; its spread is pooled over all thawed
    months (each pass against its own month's median), because a few passes cannot say how much a pixel
    varies. Frozen and wet snow pool their own state."""
    months = np.array([t.month for t in times])
    keys = pass_keys(times, states)
    out: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    thawed_dev = np.full_like(residual, np.nan)
    for m in range(1, 13):
        near = [(m - 2) % 12 + 1, m, m % 12 + 1]
        rows = baseline & (states == "thawed") & np.isin(months, near)
        n = np.isfinite(residual[rows]).sum(axis=0)
        med = _nanmedian(residual[rows], axis=0) if rows.any() else np.full(residual.shape[1], np.nan)
        med = np.where(n >= min_n, med, np.nan)
        own = baseline & (states == "thawed") & (months == m)
        thawed_dev[own] = residual[own] - med
        out[f"thawed-{m:02d}"] = (med, None)
    n_thawed = np.isfinite(thawed_dev).sum(axis=0)
    spread_thawed = np.where(n_thawed >= min_n,
                             np.maximum(1.4826 * _nanmedian(np.abs(thawed_dev), axis=0), floor), np.nan)
    for m in range(1, 13):
        out[f"thawed-{m:02d}"] = (out[f"thawed-{m:02d}"][0], spread_thawed)
    for st in ("frozen", "wet_snow"):
        rows = baseline & (states == st)
        sub = residual[rows]
        n = np.isfinite(sub).sum(axis=0)
        if rows.any():
            med = _nanmedian(sub, axis=0)
            spread = np.maximum(1.4826 * _nanmedian(np.abs(sub - med), axis=0), floor)
        else:
            med = spread = np.full(residual.shape[1], np.nan)
        out[st] = (np.where(n >= min_n, med, np.nan), np.where(n >= min_n, spread, np.nan))
    return {k: v for k, v in out.items() if k in set(keys)}


YEAR_AGO_DAYS = 365
YEAR_AGO_WINDOW_DAYS = 30  # the passes of the same orbit this many days either side of a year earlier


def year_ago(values: np.ndarray, times: list[datetime], states: np.ndarray,
             window_days: int = YEAR_AGO_WINDOW_DAYS) -> np.ndarray:
    """Each pass minus the median of the same orbit's passes in the same ground state a year earlier (within
    window_days). A change is then what is new since the same season last year: the slow growth of a
    right-of-way and a clearing older than a year drop out, the season cancels, and a lasting change stays
    visible for a year. NaN where a year earlier has no pass in the same state."""
    out = np.full_like(values, np.nan)
    t = np.array([x.timestamp() for x in times])
    year, win = YEAR_AGO_DAYS * 86400, window_days * 86400
    for i in range(values.shape[0]):
        rows = (np.abs(t - (t[i] - year)) <= win) & (states == states[i])
        if rows.any():
            out[i] = values[i] - _nanmedian(values[rows], axis=0)
    return out


def pooled_normal(values: np.ndarray, rows: np.ndarray, floor: float, min_n: int = MIN_BASELINE) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """One normal for every pass: (median, spread) per column over `rows`, under the key 'all'."""
    sub = values[rows]
    n = np.isfinite(sub).sum(axis=0)
    med = _nanmedian(sub, axis=0)
    spread = np.maximum(1.4826 * _nanmedian(np.abs(sub - med), axis=0), floor)
    return {"all": (np.where(n >= min_n, med, np.nan), np.where(n >= min_n, spread, np.nan))}


def standardise(residual: np.ndarray, states: np.ndarray, norm: dict[str, tuple[np.ndarray, np.ndarray]]) -> np.ndarray:
    """z per pass and column against the normal of the pass's ground state; NaN for an unknown state."""
    z = np.full_like(residual, np.nan)
    for s, (med, spread) in norm.items():
        rows = states == s
        z[rows] = (residual[rows] - med) / spread
    return z


def span_means(z: np.ndarray, span_of: np.ndarray, n_spans: int, min_share: float = MIN_VALID_SHARE) -> np.ndarray:
    """[n, spans]: the mean z of each span's columns per pass, NaN where under min_share of them have a value."""
    out = np.full((z.shape[0], n_spans), np.nan)
    for j in range(n_spans):
        cols = span_of == j
        if not cols.any():
            continue
        sub = z[:, cols]
        ok = np.isfinite(sub).mean(axis=1) >= min_share
        with np.errstate(all="ignore"):
            m = np.nanmean(np.where(np.isfinite(sub), sub, np.nan), axis=1) if ok.any() else np.full(z.shape[0], np.nan)
        out[ok, j] = m[ok]
    return out


SHORT_GAP_DAYS = 8  # two satellites on one orbit: six days apart; one satellite: twelve


def gap_classes(times: list[datetime]) -> np.ndarray:
    """Per pass: 0 for the first, 1 when the previous pass of the orbit was at most SHORT_GAP_DAYS before, else 2."""
    out = np.zeros(len(times), dtype=int)
    for i in range(1, len(times)):
        out[i] = 1 if (times[i] - times[i - 1]).days <= SHORT_GAP_DAYS else 2
    return out


def lag1(values: np.ndarray, rows: np.ndarray) -> float:
    """The lag-1 correlation of consecutive passes, pooled over the columns, for the passes in `rows` (each
    with its previous pass); 0 without enough pairs."""
    idx = np.flatnonzero(rows[1:]) + 1
    a, b = values[idx - 1].ravel(), values[idx].ravel()
    ok = np.isfinite(a) & np.isfinite(b)
    if ok.sum() < 30:
        return 0.0
    r = float(np.corrcoef(a[ok], b[ok])[0, 1])
    return min(max(r, 0.0), 0.95)


def prewhiten(values: np.ndarray, gaps: np.ndarray, rho: dict[int, float]) -> np.ndarray:
    """A span's slowly wandering ground (moisture, growth) makes consecutive passes alike, and a sum of alike
    passes would raise an alarm by itself. Each pass is replaced by what the previous pass did not already say:
    (z_i - rho z_(i-1)) / sqrt(1 - rho^2), with rho for the gap to the previous pass. A lasting change still
    shows on every pass after it, at (1 - rho) / sqrt(1 - rho^2) of its size."""
    out = values.copy()
    for i in range(1, values.shape[0]):
        r = rho.get(int(gaps[i]), 0.0)
        if r <= 0:
            continue
        prev = values[i - 1]
        ok = np.isfinite(prev) & np.isfinite(values[i])
        out[i] = np.where(ok, (values[i] - r * prev) / np.sqrt(1 - r * r), values[i])
    return out


def cusum(values: np.ndarray, drift: float = DRIFT) -> tuple[np.ndarray, np.ndarray]:
    """Two-sided CUSUM down the first axis; a NaN value leaves the sums as they were. Returns (upper, lower)."""
    up = np.zeros_like(values, dtype=float)
    lo = np.zeros_like(values, dtype=float)
    u = np.zeros(values.shape[1:])
    d = np.zeros(values.shape[1:])
    for i in range(values.shape[0]):
        v = values[i]
        ok = np.isfinite(v)
        u = np.where(ok, np.maximum(0.0, u + v - drift), u)
        d = np.where(ok, np.maximum(0.0, d - v - drift), d)
        up[i], lo[i] = u, d
    return up, lo


@dataclass
class OrbitEvidence:
    """One orbit's evidence per span after each of its passes in the evaluated period."""

    orbit: int
    times: list[datetime]
    level: np.ndarray  # [passes, spans]: max over polarisations and sides of the CUSUM, as a share of the threshold
    sign: np.ndarray  # [passes, spans]: +1 brighter, -1 darker, 0 none, for the strongest of them
    checked: np.ndarray  # [passes, spans]: whether the pass could compare the span


def orbit_evidence(orbit: int, times: list[datetime], z_span: dict[str, np.ndarray], evaluated: np.ndarray,
                   threshold: float = THRESHOLD, drift: float = DRIFT) -> OrbitEvidence:
    """The CUSUM evidence of one orbit over its evaluated passes from the standardised span values per polarisation."""
    levels, signs, checked = [], [], None
    for pol, zs in z_span.items():
        up, lo = cusum(zs[evaluated], drift)
        levels.append(np.stack([up, lo]) / threshold)
        signs.append(np.stack([np.ones_like(up), -np.ones_like(lo)]))
        ok = np.isfinite(zs[evaluated])
        checked = ok if checked is None else (checked | ok)
    lv = np.concatenate(levels)  # [2 * pols, passes, spans]
    sg = np.concatenate(signs)
    best = np.argmax(lv, axis=0)
    level = np.take_along_axis(lv, best[None], axis=0)[0]
    sign = np.where(level > 0, np.take_along_axis(sg, best[None], axis=0)[0], 0)
    return OrbitEvidence(orbit, [t for t, e in zip(times, evaluated) if e], level, sign.astype(int), checked)


@dataclass
class SpanVerdict:
    span: int
    checked: bool  # at least one pass compared the span
    alarm: bool  # at the newest pass: at least MIN_ORBITS orbits in alarm
    first_seen_at: datetime | None  # the pass at which the current alarm began
    last_pass_at: datetime | None  # the newest pass that compared the span
    passes_agreeing: int  # passes since first_seen_at at which the alarm held, consecutive up to the newest
    orbits_in_alarm: list[int] = field(default_factory=list)
    ever_alarm_at: datetime | None = None  # the first pass at which the span was ever in alarm in the period
    level: float = 0.0  # the second-strongest orbit's evidence at the newest pass, as a share of the threshold


def combine(evidence: list[OrbitEvidence], n_spans: int, min_orbits: int = MIN_ORBITS,
            trail: list | None = None) -> list[SpanVerdict]:
    """Walks all orbits' passes in time order and keeps, per span, each orbit's latest level; a span is in alarm
    while at least min_orbits orbits are at or above the threshold. With `trail`, appends per pass
    (time, orbit, the spans it compared, the orbits in alarm per span after it)."""
    timeline = sorted((t, k, i) for k, ev in enumerate(evidence) for i, t in enumerate(ev.times))
    latest = np.zeros((len(evidence), n_spans))
    out = []
    first = [None] * n_spans
    ever = [None] * n_spans
    agree = [0] * n_spans
    last = [None] * n_spans
    for t, k, i in timeline:
        ev = evidence[k]
        ok = ev.checked[i]
        latest[k, ok] = ev.level[i, ok]
        counts = (latest >= 1.0).sum(axis=0)
        in_alarm = counts >= min_orbits
        if trail is not None:
            trail.append((t, ev.orbit, ok.copy(), counts.copy()))
        for j in np.flatnonzero(ok):
            last[j] = t
        for j in range(n_spans):
            if not ok[j]:
                continue
            if in_alarm[j]:
                if first[j] is None:
                    first[j] = t
                    agree[j] = 0
                if ever[j] is None:
                    ever[j] = t
                agree[j] += 1
            else:
                first[j], agree[j] = None, 0
    in_alarm = (latest >= 1.0).sum(axis=0) >= min_orbits
    for j in range(n_spans):
        lv = np.sort(latest[:, j])[::-1]
        out.append(SpanVerdict(
            j, last[j] is not None, bool(in_alarm[j]), first[j], last[j], agree[j],
            [evidence[k].orbit for k in range(len(evidence)) if latest[k, j] >= 1.0], ever[j],
            float(lv[min_orbits - 1]) if len(lv) >= min_orbits else 0.0,
        ))
    return out


def current_run(times_counts: list[tuple[datetime, int]], min_orbits: int = MIN_ORBITS) -> tuple[datetime | None, int]:
    """From one span's passes in time order with the orbits in alarm after each: (when the current alarm began,
    the passes since then at which it held); (None, 0) when the newest pass is not in alarm."""
    first, n = None, 0
    for t, c in times_counts:
        if c >= min_orbits:
            first = first or t
            n += 1
        else:
            first, n = None, 0
    return first, n


def years_between(a: date, b: date) -> float:
    return (b - a).days / 365.25
