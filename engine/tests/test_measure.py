from ggengine.measure import detection, false_alarms, wilson


def test_wilson_interval_brackets_the_share():
    lo, hi = wilson(8, 10)
    assert lo < 0.8 < hi and 0 <= lo and hi <= 1
    assert wilson(0, 0) is None


def test_false_alarms_keep_their_window_and_count_per_100km():
    labels = {"window": {"from": "2026-05-01", "to": "2026-11-26"}, "judged_by": "P", "how": "photo",
              "findings": [{"label": "real", "in_queue": True}, {"label": "false_alarm", "in_queue": True},
                           {"label": "false_alarm", "in_queue": False}]}
    r = false_alarms(labels, 50.0)
    assert (r["findings"], r["real"], r["false_alarms"], r["false_alarms_still_in_queue"]) == (3, 1, 2, 1)
    assert r["per_100km_in_window"]["false_alarms"] == 4.0
    assert r["window"]["from"] == "2026-05-01"


def test_detection_share_names_what_was_missed():
    r = detection([1, 2, 3, 4], {1, 2, 3})
    assert (r["felled"], r["detected"], r["share"], r["missed_exp_ids"]) == (4, 3, 0.75, [4])
