"""Explainers (decisions T19, T22, P4): what a register or the operator's own work list says about a change,
and whether the claim holds.

An explainer does not vouch for itself. A change is explained only when the claim fits what was seen:

- *Where.* At least `COVER_MIN` of the changed area lies inside explainers, with a positional tolerance of
  `TOLERANCE_M`. A change that reaches beyond what was declared is `wider_than_declared`: the residual stays.
- *When.* The explainer was valid while the change could happen. A forest-use declaration is valid three
  years from its arrival; one that had run out before the window began is not a candidate at all, and one
  that arrived only after the change was seen is `before_declaration`: it explains nothing.

- *What.* A felling or a clearing leaves slash and ground vegetation; bare soil or earthworks is another kind
  of change. Where at least `BARE_SHARE_MIN` of what an explainer covers ended as bare ground (layers.py), its
  claim is `different_kind`. A declaration of land-use change is the exception: bare ground is what it declares.

The operator's own work list is simulated in the demo and always marked so: one row per span of a stated
section, the right-of-way of the parallel 110 kV line inside the span's corridor. Because the same checks
apply to it, a change outside that strip stays unexplained.

Geometry and dates in, a verdict out: deterministic and tested. The registers are read in sources.py.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from shapely import make_valid
from shapely.geometry import LineString, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

TOLERANCE_M = 10.0  # the positional tolerance between a register's polygon and a 20 m pixel
COVER_MIN = 0.8  # the share of the changed area explainers must cover to explain the change
DECLARATION_VALID_YEARS = 3  # a forest-use declaration is valid three years from its arrival
BARE_SHARE_MIN = 0.5  # the share of bare ground in what an explainer covers that makes it another kind of change

DECLARATION = "forest_use_declaration"
WORKLIST = "operator_worklist"
FIELD_PARCEL = "field_parcel"
BUILDING_PERMIT = "building_permit"
SOIL_EXTRACTION = "soil_extraction"
# A permit is a point (the building's centre, the extraction site's coordinates); the work around it is a site.
BUILDING_SITE_M = 75.0  # the construction site around a permitted building: an assumption, said where shown
EXTRACTION_SITE_M = 200.0  # the pit around a soil extraction permit's point: an assumption, said where shown
BUILDING_VALID_YEARS = 5  # a building permit without a completion date stands this long from the decision
PARCEL_VALID_YEARS_AFTER = 1  # a parcel of year Y also stands for Y + 1, until that year's parcels are published
# Purpose code 5 is "Maankäytönmuodon muutos", land-use change, in the Forest Centre's own code list 1013
# ("Metsänkäyttöilmoitusten koodisto- ja tietokantakuvaus", file dated 10.2.2022, read on 28.11.2026). That such
# fellings beside the line are the grid company's own project is the team's reading until Fingrid confirms it.
OWN_PROJECT_PURPOSE = 5


@dataclass(frozen=True)
class Explainer:
    """A row of the explainer table."""

    kind: str
    source: str  # the register and its own id; unique, so a rerun updates the row in place
    geom: BaseGeometry  # EPSG:3067
    valid_from: datetime | None
    valid_to: datetime | None
    version: str | None = None
    simulated: bool = False
    exp_id: int | None = None

    @property
    def own_project(self) -> bool:
        """A declaration filed with the purpose code of the grid company's own project (decision T32)."""
        return self.kind == DECLARATION and (self.version or "").startswith(f"purpose-{OWN_PROJECT_PURPOSE} ")

    @property
    def declares_bare_ground(self) -> bool:
        """A declaration of land-use change, or a field: ground that ends bare is what it says (ploughing,
        harvest, felling for a new use)."""
        return self.own_project or self.kind in (FIELD_PARCEL, BUILDING_PERMIT, SOIL_EXTRACTION)


def field_parcels(features: list[dict]) -> list[Explainer]:
    """Ruokavirasto's agricultural parcels (the open GSAA layer of a year): a change on a field is farming
    (ploughing, sowing, harvest, a new field). A parcel of year Y is valid from 1 January of Y to the end of
    Y + PARCEL_VALID_YEARS_AFTER, because a field stays a field and the newest year is published late. The crop
    code is kept in `version` as the register gives it."""
    out = []
    for f in features:
        p = f.get("properties") or {}
        year = p.get("VUOSI")
        # TUNNUS from 2023 on; the 2022 layer and older have only the parcel's base number and its number.
        ident = p.get("TUNNUS") if p.get("TUNNUS") is not None else (
            f"{p.get('PERUSLOHKOTUNNUS')}-{p.get('LOHKONUMERO')}" if p.get("PERUSLOHKOTUNNUS") else None)
        if not year or ident is None or not f.get("geometry"):
            continue
        geom = shape(f["geometry"])
        out.append(Explainer(
            FIELD_PARCEL, f"ruokavirasto:{year}:{ident}", geom if geom.is_valid else make_valid(geom),
            datetime(int(year), 1, 1, tzinfo=timezone.utc),
            datetime(int(year) + PARCEL_VALID_YEARS_AFTER, 12, 31, 23, 59, tzinfo=timezone.utc),
            f"crop-{p.get('KASVIKOODI')} {p.get('KASVIKOODI_SELITE_FI') or ''}".strip(),
        ))
    return out


def _date(text) -> datetime | None:
    if not text:
        return None
    return datetime.fromisoformat(str(text).rstrip("Z")[:10]).replace(tzinfo=timezone.utc)


def building_permits(features: list[dict]) -> list[Explainer]:
    """SYKE's open building permits (Ryhti), lon/lat points: a construction site of BUILDING_SITE_M around the
    building, valid from the decision to a year after completion, or to the lapse date, or BUILDING_VALID_YEARS
    after the decision. The kind of work, the use and the state are kept in `version`."""
    from pyproj import Transformer
    from shapely.geometry import Point

    to3067 = Transformer.from_crs("EPSG:4326", "EPSG:3067", always_xy=True)
    out = []
    for f in features:
        p, g = f.get("properties") or {}, f.get("geometry") or {}
        decided = _date(p.get("paatospaivamaara"))
        if not decided or g.get("type") != "Point":
            continue
        done, lapsed = _date(p.get("valmistumispaivamaara")), _date(p.get("raukeamispaivamaara"))
        if done:
            valid_to = done + timedelta(days=365)
        elif lapsed:
            valid_to = lapsed
        else:
            valid_to = decided + timedelta(days=365 * BUILDING_VALID_YEARS)
        x, y = to3067.transform(*g["coordinates"][:2])
        out.append(Explainer(
            BUILDING_PERMIT, f"ryhti:{p.get('rakennusavain')}:{p.get('pysyva_lupatunnus')}",
            Point(x, y).buffer(BUILDING_SITE_M), decided, valid_to,
            f"{p.get('toimenpiteen_laji')}; {p.get('paaasiallinen_kayttotarkoitus')}; {p.get('toimenpiteen_tila')}",
        ))
    return out


def extraction_permits(features: list[dict]) -> list[Explainer]:
    """SYKE's open soil extraction permits (points in EPSG:3067): a pit of EXTRACTION_SITE_M around the point, valid
    from the permit's start to its end. A permit that has ended explains nothing after its end, and says so where
    it is shown as nearby."""
    from shapely.geometry import shape as to_shape

    out = []
    for f in features:
        p = f.get("properties") or {}
        start, end = _date(p.get("luvanalkamispvm")), _date(p.get("luvanpaattymispvm"))
        if not start or not end or not f.get("geometry"):
            continue
        out.append(Explainer(
            SOIL_EXTRACTION, f"syke:maa-aines:{p.get('lupa_id')}", to_shape(f["geometry"]).buffer(EXTRACTION_SITE_M),
            start, end, f"permit {p.get('lupatunnus')}; {p.get('tilanimet') or ''}; until {end.date().isoformat()}",
        ))
    return out


def declarations(features: list[dict], valid_at: datetime) -> list[Explainer]:
    """Forest-use declarations from the Forest Centre's WFS features that are still valid at `valid_at`
    or arrived after it. The purpose and the practice codes are kept in `version` as the register gives them."""
    out = []
    for f in features:
        p = f.get("properties") or {}
        arrived = p.get("DECLARATIONARRIVALDATE")
        if not arrived or not f.get("geometry"):
            continue
        valid_from = datetime.fromisoformat(arrived)
        try:
            valid_to = valid_from.replace(year=valid_from.year + DECLARATION_VALID_YEARS)
        except ValueError:  # 29 February
            valid_to = valid_from.replace(year=valid_from.year + DECLARATION_VALID_YEARS, day=28)
        if valid_to < valid_at:
            continue
        geom = shape(f["geometry"])
        out.append(Explainer(
            DECLARATION, f"metsakeskus:{f['id']}", geom if geom.is_valid else make_valid(geom), valid_from, valid_to,
            f"purpose-{p.get('CUTTINGPURPOSE')} practice-{p.get('CUTTINGREALIZATIONPRACTICE')}",
        ))
    return out


def worklist(spans: list[tuple[str, BaseGeometry]], parallel: LineString, width_m: float, from_span: str,
             to_span: str, valid_from: datetime, valid_to: datetime) -> list[Explainer]:
    """The simulated work list: for each span from `from_span` to `to_span`, the parallel line's right-of-way
    (`width_m` on each side) inside the span's corridor."""
    strip = parallel.buffer(width_m)
    out = []
    for span_id, corridor in spans:
        if not (from_span <= span_id <= to_span):
            continue
        part = corridor.intersection(strip)
        if part.is_empty or part.area <= 0:
            continue
        out.append(Explainer(WORKLIST, f"simulated:worklist:{span_id}", part, valid_from, valid_to,
                             "simulated-1", simulated=True))
    return out


@dataclass(frozen=True)
class Explanation:
    explained: bool
    explainer: Explainer | None  # the one named on the event: it covers most of the change, held or rejected
    covered_share: float  # of the changed area inside explainers that hold
    rejected: tuple[str, ...]  # why the change is not explained, when a claim was made


def _claims(change: BaseGeometry, t_start: datetime, t_end: datetime, candidates: list[Explainer],
            bare: BaseGeometry | None) -> tuple[list, list, list]:
    """The claims on a change as (covered area, source, explainer, covered part): those that hold, those that
    arrived too late and those that declare another kind of change."""
    holding, late, other_kind = [], [], []
    for e in candidates:
        part = change.intersection(e.geom.buffer(TOLERANCE_M))
        if part.is_empty or part.area <= 0:
            continue
        if e.valid_to is not None and e.valid_to < t_start:
            continue  # it had run out before the change could begin: no claim
        claim = (part.area, e.source, e, part)
        if e.valid_from is not None and e.valid_from > t_end:
            late.append(claim)
        elif (bare is not None and not bare.is_empty and not e.declares_bare_ground
              and part.intersection(bare).area / part.area >= BARE_SHARE_MIN):
            other_kind.append(claim)
        else:
            holding.append(claim)
    return holding, late, other_kind


def explain(change: BaseGeometry, t_start: datetime, t_end: datetime, candidates: list[Explainer],
            bare: BaseGeometry | None = None) -> Explanation:
    """Whether the explainers explain a change seen between `t_start` and `t_end`; `bare` is the part of the
    change that ended as bare ground."""
    area = change.area
    if area <= 0:
        return Explanation(False, None, 0.0, ())
    holding, late, other_kind = _claims(change, t_start, t_end, candidates, bare)
    covered = min(1.0, unary_union([part for *_, part in holding]).area / area) if holding else 0.0
    if covered >= COVER_MIN:
        return Explanation(True, max(holding, key=lambda t: t[:2])[2], round(covered, 4), ())
    reasons = ((("wider_than_declared",) if holding else ()) + (("before_declaration",) if late else ())
               + (("different_kind",) if other_kind else ()))
    claims = holding + late + other_kind
    named = max(claims, key=lambda t: t[:2])[2] if claims else None
    return Explanation(False, named, round(covered, 4), reasons)


STRIP_CLAIM_MIN_M2 = 1000.0  # a declaration must cover at least 0.1 ha of the strip to speak for a radar change


def explain_strip(strip: BaseGeometry, seen_at: datetime, candidates: list[Explainer]) -> Explanation:
    """Whether a declaration explains a change the per-pass radar saw in a span's strip beside the line.

    The radar says when (the pass that began the alarm) and in which span's strip, not which pixels, so the
    claim is checked at that grain: a declaration valid when the radar saw the change, covering at least
    0.1 ha of the strip. A declaration that arrived after the radar saw the change does not explain it
    (`before_declaration`). The kind of change cannot be checked from the radar alone."""
    holding, late = [], []
    for e in candidates:
        part = strip.intersection(e.geom.buffer(TOLERANCE_M))
        if part.is_empty or part.area < STRIP_CLAIM_MIN_M2:
            continue
        if e.valid_to is not None and e.valid_to < seen_at:
            continue
        (late if e.valid_from is not None and e.valid_from > seen_at else holding).append((part.area, e.source, e))
    if holding:
        best = max(holding, key=lambda t: t[:2])
        return Explanation(True, best[2], round(min(1.0, best[0] / strip.area), 4) if strip.area else 0.0, ())
    if late:
        return Explanation(False, max(late, key=lambda t: t[:2])[2], 0.0, ("before_declaration",))
    return Explanation(False, None, 0.0, ())


def area_explained(changes: list[tuple], candidates: list[Explainer]) -> float:
    """The changed area (m2) inside explainers that hold, over all changes: the explanation rate by area.
    Each change is (changed pixels, t_start, t_end) or (changed pixels, t_start, t_end, bare ground)."""
    total = 0.0
    for change, t_start, t_end, *rest in changes:
        holding, _, _ = _claims(change, t_start, t_end, candidates, rest[0] if rest else None)
        if holding:
            total += unary_union([part for *_, part in holding]).area
    return total
