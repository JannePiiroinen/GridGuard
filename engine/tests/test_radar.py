"""Tests for the Sentinel-1 layer: the pixel's own normal, the reference, the season-signed score."""

import numpy as np
import pytest

from ggengine import radar

CYCLE = np.array([-15.0, -15.5, -14.5, -13.5, -13.0, -12.8, -12.9, -13.0, -13.2, -13.6, -14.2, -14.8])


def mosaics(years: int = 4, shape: tuple[int, int] = (4, 5), noise: float = 0.5, seed: int = 0):
    """`years` of monthly values: a seasonal cycle, a level of its own for each pixel, and noise."""
    rng = np.random.default_rng(seed)
    month = np.tile(np.arange(1, 13), years)
    level = rng.normal(0, 1.0, shape)
    stack = CYCLE[month - 1][:, None, None] + level[None] + rng.normal(0, noise, (len(month), *shape))
    return stack.astype(np.float32), month, level


def test_the_normal_is_the_pixels_own_month_and_the_spread_its_own_year_to_year_noise():
    stack, month, level = mosaics()
    baseline = np.arange(len(month)) < 36
    normal, spread = radar.seasonal_normal(stack, month, baseline)
    assert normal.shape == (12, 4, 5) and spread.shape == (4, 5)
    error = normal - (CYCLE[:, None, None] + level[None])  # the cycle and the pixel's own level
    assert 0.25 < error.std() < 0.45, "the median of three years of noise 0.5"
    assert np.percentile(np.abs(error), 99) < 1.0
    # A month against the median of the two other years: noise * sqrt(1.5), about 0.61.
    assert 0.3 < spread.min() and spread.max() < 1.0


def test_a_month_seen_in_too_few_years_has_no_normal():
    stack, month, _ = mosaics()
    baseline = np.arange(len(month)) < 36
    stack[[0, 12], 1, 1] = np.nan  # January missing in two of the three baseline years
    normal, _ = radar.seasonal_normal(stack, month, baseline)
    assert np.isnan(normal[0, 1, 1]) and np.isfinite(normal[1, 1, 1])
    z = radar.anomalies(stack[36:], month[36:], *radar.seasonal_normal(stack, month, baseline))
    assert np.isnan(z[0, 1, 1]) and np.isfinite(z[1, 1, 1])


def test_a_change_shows_in_the_pixels_own_units():
    stack, month, _ = mosaics()
    baseline = np.arange(len(month)) < 36
    stack[36:, 2, 3] -= 3.0  # one pixel is 3 dB darker in the evaluated year
    normal, spread = radar.seasonal_normal(stack, month, baseline)
    z = radar.anomalies(stack[36:], month[36:], normal, spread)
    assert z.shape == (12, 4, 5)
    assert np.median(z[:, 2, 3]) < -3.0, "3 dB against a spread of about 0.6 dB"
    others = np.delete(z.reshape(12, -1), 2 * 5 + 3, axis=1)
    assert abs(np.median(others)) < 0.5


def test_a_pixel_that_repeated_itself_is_not_infinitely_sure():
    stack, month, _ = mosaics(noise=0.0)
    _, spread = radar.seasonal_normal(stack, month, np.arange(len(month)) < 36)
    assert np.allclose(spread, radar.MIN_SPREAD_DB)


def test_the_areas_own_change_cancels():
    rng = np.random.default_rng(1)
    z = rng.normal(0, 1, (6, 40))
    reference = rng.normal(0, 1, (6, 400))
    quiet = radar.subtract_reference(z, reference)
    weather = np.array([0.0, 2.5, -1.0, 0.0, 3.0, 0.0])[:, None]  # snow and rain move everything
    assert np.allclose(radar.subtract_reference(z + weather, reference + weather), quiet)
    assert np.isnan(radar.subtract_reference(z, reference[:, :0])).all(), "no reference, not checked"


def test_the_score_is_about_standard_normal_without_change():
    rng = np.random.default_rng(2)
    weights = np.array([-1.0, -1.0, -1.0, -0.5, 0.0, 0.0, 0.5, 1.0, 1.0, 1.0, 2.0, -2.0])
    score, months = radar.season_score(rng.normal(0, 1, (12, 20000)), weights)
    assert abs(score.mean()) < 0.03 and 0.97 < score.std() < 1.03
    assert (months == 10).all(), "a month with no weight does not count"


def test_the_score_is_signed_by_season_and_survives_missing_months():
    weights = np.array([-1.0] * 6 + [1.0] * 6)
    felled = np.array([-2.0] * 6 + [2.0] * 6)  # darker in spring, brighter in autumn
    z = np.column_stack([felled, -felled, np.where(np.arange(12) < 4, np.nan, felled),
                         np.where(np.arange(12) < 7, np.nan, felled)])
    score, months = radar.season_score(z, weights)
    assert score[0] == pytest.approx(24 / np.sqrt(12))
    assert score[1] == pytest.approx(-24 / np.sqrt(12)), "the opposite pattern is not this change"
    assert score[2] == pytest.approx(16 / np.sqrt(8)) and months[2] == 8
    assert np.isnan(score[3]) and months[3] == 5, "too few months to say anything"


def test_the_weights_are_the_change_minus_the_unchanged_and_need_enough_pixels():
    w = radar.month_weights(np.array([-60.0, 90.0, -10.0]), np.array([40, 45, 5]),
                            np.array([10.0, 20.0, 0.0]), np.array([200, 200, 200]))
    assert w == pytest.approx([-1.55, 1.9, 0.0])


def test_standardising_uses_the_unchanged_pixels_and_refuses_too_few():
    rng = np.random.default_rng(3)
    unchanged = rng.normal(0.4, 2.0, 5000)
    out = radar.standardise(np.array([0.4, 4.4]), unchanged)
    assert out[0] == pytest.approx(0.0, abs=0.1) and out[1] == pytest.approx(2.0, abs=0.15)
    assert np.isnan(radar.standardise(np.array([1.0]), unchanged[:10])).all()


def line(spans: int = 12, per_span: int = 60, features: int = 8, changed_spans: int = 8, seed: int = 4):
    """A line of spans with one kind of ground: in the first spans 20 pixels changed, bright in the last features."""
    rng = np.random.default_rng(seed)
    n = spans * per_span
    z = rng.normal(0, 1, (features, n))
    pixels = [np.arange(i * per_span, (i + 1) * per_span) for i in range(spans)]
    changed = np.zeros(n, dtype=bool)
    for i in range(changed_spans):
        changed[pixels[i][:20]] = True
    z[features // 2:, changed] += 2.0
    return z, pixels, changed, ~changed


def test_changed_ground_scores_high_and_unchanged_ground_about_standard_normal():
    z, pixels, changed, stable = line()
    k = radar.score_class(z, pixels, changed, stable)
    assert len(k.scores) == 12 and all(len(s) == 60 for s in k.scores)
    assert k.changed.mean() > 3.0
    assert abs(np.median(k.unchanged)) < 0.2 and 0.8 < k.unchanged.std() < 1.2
    assert (k.weights[4:] > 1.5).all() and (np.abs(k.weights[:4]) < 0.5).all()


def test_a_span_never_teaches_or_references_itself():
    z, pixels, changed, stable = line()
    with_labels = radar.score_class(z, pixels, changed, stable)
    cleared = changed.copy()
    cleared[pixels[3]] = False  # forget what Sentinel-2 saw on span 3
    without = radar.score_class(z, pixels, cleared, stable)
    assert np.allclose(with_labels.scores[3], without.scores[3]), "its own labels were never in its weights"
    assert not np.allclose(with_labels.scores[2], without.scores[2]), "but they teach the other spans"
    # Its own ground is not its reference either: a change of the whole span stays a change.
    shifted = z.copy()
    shifted[4:, pixels[3]] += 2.0
    moved = radar.score_class(shifted, pixels, changed, stable)
    assert np.median(moved.scores[3] - with_labels.scores[3]) > 3.0


def test_weather_over_the_whole_line_changes_no_score():
    z, pixels, changed, stable = line()
    quiet = radar.score_class(z, pixels, changed, stable)
    snow = z + np.array([0, 3.0, 0, -2.0, 0, 0, 4.0, 0])[:, None]
    again = radar.score_class(snow, pixels, changed, stable)
    for a, b in zip(quiet.scores, again.scores):
        assert np.allclose(a, b)


def test_without_enough_seen_change_nothing_is_scored():
    z, pixels, changed, stable = line(changed_spans=1)  # 20 changed pixels on the whole line
    k = radar.score_class(z, pixels, changed, stable)
    assert all(np.isnan(s).all() for s in k.scores) and len(k.changed) == 0
