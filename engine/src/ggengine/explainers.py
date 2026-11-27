"""Explainers (decisions T19, T22, P4): what a register or the operator's own work list says about a change,
and whether the claim holds.

An explainer does not vouch for itself. A change is explained only when the claim fits what was seen:

- *Where.* At least `COVER_MIN` of the changed area lies inside explainers, with a positional tolerance of
  `TOLERANCE_M`. A change that reaches beyond what was declared is `wider_than_declared`: the residual stays.
- *When.* The explainer was valid while the change could happen. A forest-use declaration is valid three
  years from its arrival; one that had run out before the window began is not a candidate at all, and one
  that arrived only after the change was seen is `before_declaration`: it explains nothing.

The third check of decision P4, a change of another kind than declared, is not here yet.

The operator's own work list is simulated in the demo and always marked so: one row per span of a stated
section, the right-of-way of the parallel 110 kV line inside the span's corridor. Because the same checks
apply to it, a change outside that strip stays unexplained.

Geometry and dates in, a verdict out: deterministic and tested. The registers are read in sources.py.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from shapely import make_valid
from shapely.geometry import LineString, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

TOLERANCE_M = 10.0  # the positional tolerance between a register's polygon and a 20 m pixel
COVER_MIN = 0.8  # the share of the changed area explainers must cover to explain the change
DECLARATION_VALID_YEARS = 3  # a forest-use declaration is valid three years from its arrival

DECLARATION = "forest_use_declaration"
WORKLIST = "operator_worklist"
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


def explain(change: BaseGeometry, t_start: datetime, t_end: datetime, candidates: list[Explainer]) -> Explanation:
    """Whether the explainers explain a change seen between `t_start` and `t_end`."""
    area = change.area
    if area <= 0:
        return Explanation(False, None, 0.0, ())
    holding, late = [], []
    for e in candidates:
        part = change.intersection(e.geom.buffer(TOLERANCE_M))
        if part.is_empty or part.area <= 0:
            continue
        if e.valid_to is not None and e.valid_to < t_start:
            continue  # it had run out before the change could begin: no claim
        if e.valid_from is not None and e.valid_from > t_end:
            late.append((part.area, e.source, e, part))
            continue
        holding.append((part.area, e.source, e, part))
    covered = min(1.0, unary_union([part for *_, part in holding]).area / area) if holding else 0.0
    if covered >= COVER_MIN:
        return Explanation(True, max(holding, key=lambda t: t[:2])[2], round(covered, 4), ())
    reasons = (("wider_than_declared",) if holding else ()) + (("before_declaration",) if late else ())
    claims = holding + late
    named = max(claims, key=lambda t: t[:2])[2] if claims else None
    return Explanation(False, named, round(covered, 4), reasons)


def area_explained(changes: list[tuple[BaseGeometry, datetime, datetime]], candidates: list[Explainer]) -> float:
    """The changed area (m2) inside explainers that hold, over all changes: the explanation rate by area."""
    total = 0.0
    for change, t_start, t_end in changes:
        parts = [change.intersection(e.geom.buffer(TOLERANCE_M)) for e in candidates
                 if not (e.valid_to is not None and e.valid_to < t_start)
                 and not (e.valid_from is not None and e.valid_from > t_end)]
        parts = [p for p in parts if not p.is_empty]
        if parts:
            total += unary_union(parts).area
    return total
