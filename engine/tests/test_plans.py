"""Tests for the acquisition plans: the file list, the KML reader and each span's next free pass."""

from datetime import datetime, timezone

from shapely.geometry import LineString

from ggengine import plans

UTC = timezone.utc
NOW = datetime(2026, 11, 27, 20, 0, tzinfo=UTC)

PAGE = """
<a href="/documents/d/sentinel/s1c_mp_user_20261120t180204_20261212t201100">old</a>
<a href="/documents/d/sentinel/s1c_mp_user_20261126t171528_20261218t194100">newest</a>
<a href="/documents/d/sentinel/s1c_mp_user_20261126t171528_20261218t194100">again</a>
<a href="/documents/d/sentinel/s1d_mp_user_20261127t180643_20261217t195000">d</a>
<a href="/documents/d/sentinel/s1d_mp_user_20261128t180643_20261218t195000">not yet issued</a>
<a href="/documents/d/sentinel/s1a_mp_user_20260625t173940_20260630t194000">ended</a>
"""


def placemark(mode, start, stop, ring, orbit="58"):
    coords = " ".join(f"{lon},{lat},0" for lon, lat in ring)
    return f"""
    <Placemark><name>{start}</name>
      <ExtendedData>
        <Data name="SatelliteId"><value>S1D</value></Data>
        <Data name="DatatakeId"><value>ADBB</value></Data>
        <Data name="Mode"><value>{mode}</value></Data>
        <Data name="Polarisation"><value>DV</value></Data>
        <Data name="ObservationTimeStart"><value>{start}</value></Data>
        <Data name="ObservationTimeStop"><value>{stop}</value></Data>
        <Data name="OrbitRelative"><value>{orbit}</value></Data>
      </ExtendedData>
      <LinearRing><coordinates>{coords}</coordinates></LinearRing>
    </Placemark>"""


def kml(*marks):
    body = "".join(marks)
    return f'<?xml version="1.0" encoding="iso-8859-1"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document>{body}</Document></kml>'.encode("iso-8859-1")


FINLAND = [(24.0, 61.0), (26.5, 61.0), (26.5, 63.0), (24.0, 63.0), (24.0, 61.0)]
# A span near 62 N 25.1 E in EPSG:3067, with a 30 m corridor.
CORRIDOR = LineString([(400000, 6876000), (400000, 6876400)]).buffer(30)


def test_the_page_gives_each_file_once_and_the_newest_current_per_satellite():
    files = plans.plan_files(PAGE)
    assert len(files) == 5
    current = plans.current_files(files, NOW)
    assert [f.name for f in current] == [
        "s1c_mp_user_20261126t171528_20261218t194100",
        "s1d_mp_user_20261127t180643_20261217t195000",
    ]


def test_the_reader_takes_the_fields_and_leaves_out_antimeridian_footprints():
    data = kml(
        placemark("IW", "2026-11-28T04:40:10", "2026-11-28T04:42:10", FINLAND),
        placemark("IW", "2026-11-28T05:00:00", "2026-11-28T05:01:00",
                  [(179.5, 70), (-179.5, 70), (-179.5, 72), (179.5, 72), (179.5, 70)]),
    )
    acq = plans.parse_plan(data)
    assert len(acq) == 1
    a = acq[0]
    assert (a.satellite, a.mode, a.orbit_relative) == ("S1D", "IW", 58)
    assert a.start == datetime(2026, 11, 28, 4, 40, 10, tzinfo=UTC)


def test_the_next_pass_is_the_first_future_iw_that_covers_the_corridor():
    acq = plans.parse_plan(kml(
        placemark("IW", "2026-11-27T04:40:00", "2026-11-27T04:42:00", FINLAND),  # already past
        placemark("SM", "2026-11-28T04:40:00", "2026-11-28T04:42:00", FINLAND),  # not IW
        placemark("IW", "2026-11-29T15:20:00", "2026-11-29T15:22:00", FINLAND, orbit="160"),
        placemark("IW", "2026-11-30T04:40:00", "2026-11-30T04:42:00", FINLAND, orbit="51"),
    ))
    passes = plans.passes_over({"S-001": CORRIDOR}, acq, NOW)
    assert [a.orbit_relative for a, _ in passes] == [160, 51]
    nxt = plans.next_pass(passes, ["S-001", "S-002"])
    assert nxt["S-001"].start == datetime(2026, 11, 29, 15, 20, tzinfo=UTC)
    assert nxt["S-002"] is None, "a span no plan covers has no next pass"


def test_a_span_at_the_footprints_edge_is_not_promised_a_pass():
    lon, lat = plans._reproject(CORRIDOR.centroid, plans._TO_LL).coords[0]
    edge = [(lon - 0.005, 61.0), (26.5, 61.0), (26.5, 63.0), (lon - 0.005, 63.0), (lon - 0.005, 61.0)]
    acq = plans.parse_plan(kml(placemark("IW", "2026-11-29T15:20:00", "2026-11-29T15:22:00", edge)))
    assert plans.passes_over({"S-001": CORRIDOR}, acq, NOW) == [], "inside the footprint but within the margin"
