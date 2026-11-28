from ggengine.gridweb import coverage_summary, grid_features


def test_grid_features_keep_each_way_with_its_highest_voltage():
    osm = {"elements": [
        {"type": "way", "geometry": [{"lat": 60.0, "lon": 25.0}, {"lat": 60.1, "lon": 25.0}, {"lat": 60.2, "lon": 25.1}],
         "tags": {"voltage": "110000;400000"}},
        {"type": "way", "geometry": [{"lat": 60.0, "lon": 25.0}], "tags": {}},  # one point: no line
    ]}
    feats = grid_features(osm)
    assert len(feats) == 1
    assert feats[0]["properties"]["kv"] == 400
    assert feats[0]["geometry"]["coordinates"][0] == [25.0, 60.0]


def test_coverage_summary_says_the_grid_and_the_gaps():
    cov = {"now": "2026-11-28T07:50+00:00", "window_days": 19.5,
           "grid": {"km": 10767.4, "gap_h": {"median": 23.9, "mean": 39.2, "p95": 109.0, "max": 156.7}}}
    s = coverage_summary(cov)
    assert (s["grid_km"], s["gap_h_median"], s["gap_h_p95"]) == (10767.4, 23.9, 109.0)
