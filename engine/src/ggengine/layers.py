"""Change layers per span. First: the Sentinel-2 summer change (decision T17), the main measure on
snow-free ground. The Sentinel-1 monthly mosaics are fetched here and analysed per pixel next (P3).

The Sentinel-2 rule is the one measured on the demo line in the night 26.-27.11.2026 (docs/CHANGELOG.md):
a pixel changed when NDMI fell by at least 0.12 between the summer medians and ended at most 0.35, NDVI was
at least 0.3 before (no water or shore pixels), both summers had at least 3 clear observations, and its
8-neighbour patch inside the span's zone has at least 3 pixels (0.12 ha).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from pyproj import Transformer
from rasterio.features import geometry_mask, shapes
from scipy import ndimage
from shapely import wkt
from shapely.geometry import MultiPolygon, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
import shapely

NDMI_DROP = 0.12
NDMI_AFTER_MAX = 0.35
NDVI_BEFORE_MIN = 0.30
MIN_CLEAR = 3
MIN_PATCH_PX = 3
MIN_VALID_SHARE = 0.5  # below this share of valid corridor pixels the span is unchecked
PIXEL_M2 = 400.0

S2_SOURCE = "sentinel-2-l2a:ndmi-summer"
# Bare ground: a changed pixel whose vegetation index in the summer after is under this. A felled stand keeps
# slash and ground vegetation (on the demo line the changed pixels' median is 0.55); bare soil, gravel and
# earthworks do not. What an explainer may explain depends on it (decision P4, explainers.py).
BARE_NDVI_MAX = 0.25
S2_BARE_SOURCE = "sentinel-2-l2a:bare-ground-summer"

_TO_UTM = Transformer.from_crs("EPSG:3067", "EPSG:32635", always_xy=True)
_TO_3067 = Transformer.from_crs("EPSG:32635", "EPSG:3067", always_xy=True)


def _reproject(geom: BaseGeometry, transformer: Transformer) -> BaseGeometry:
    def fn(xy: np.ndarray) -> np.ndarray:
        x, y = transformer.transform(xy[:, 0], xy[:, 1])
        return np.column_stack([x, y])

    return shapely.transform(geom, fn)


@dataclass(frozen=True)
class SpanZones:
    span_id: str
    corridor: BaseGeometry  # EPSG:32635
    reference: BaseGeometry
    zone: BaseGeometry  # the span's whole slab: corridor, guard band and reference strip

    @classmethod
    def from_wkt_3067(cls, span_id: str, corridor: str, reference: str, zone: str) -> "SpanZones":
        return cls(
            span_id,
            _reproject(wkt.loads(corridor), _TO_UTM),
            _reproject(wkt.loads(reference), _TO_UTM),
            _reproject(wkt.loads(zone), _TO_UTM),
        )


@dataclass(frozen=True)
class SpanChange:
    span_id: str
    checked: bool
    valid_share: float
    changed_m2: float | None  # changed area inside the corridor
    residual: float | None  # median NDMI change in the corridor minus that in the reference strip
    geom_3067: MultiPolygon | None  # the changed pixels inside the corridor
    bare_m2: float | None = None  # the part of the changed area that ended as bare ground
    bare_geom_3067: MultiPolygon | None = None


def changed_pixels(before: np.ndarray, after: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """before/after: bands (NDMI, NDVI, clear count). Returns (changed, valid, NDMI change after - before)."""
    ndmi_b, ndvi_b, n_b = before
    ndmi_a, _, n_a = after
    valid = (n_b >= MIN_CLEAR) & (n_a >= MIN_CLEAR) & np.isfinite(ndmi_b) & np.isfinite(ndmi_a) & np.isfinite(ndvi_b)
    delta = np.where(valid, ndmi_a - ndmi_b, np.nan)
    with np.errstate(invalid="ignore"):
        changed = valid & (-delta >= NDMI_DROP) & (ndmi_a <= NDMI_AFTER_MAX) & (ndvi_b >= NDVI_BEFORE_MIN)
    return changed, valid, delta


def drop_small_patches(changed: np.ndarray, inside: np.ndarray, min_px: int = MIN_PATCH_PX) -> np.ndarray:
    """Keeps 8-neighbour patches of at least min_px pixels, counted inside `inside`."""
    labels, n = ndimage.label(changed & inside, structure=np.ones((3, 3), dtype=int))
    if n == 0:
        return np.zeros_like(changed)
    sizes = ndimage.sum(np.ones_like(labels), labels, index=np.arange(1, n + 1))
    keep = np.zeros(n + 1, dtype=bool)
    keep[1:] = sizes >= min_px
    return keep[labels]


def span_change(zones: SpanZones, before: np.ndarray, after: np.ndarray, tf) -> SpanChange:
    """The span's Sentinel-2 summer change on a raster with affine transform `tf` (EPSG:32635)."""
    shape_ = before.shape[1:]

    def mask(geom: BaseGeometry) -> np.ndarray:
        if geom.is_empty:
            return np.zeros(shape_, dtype=bool)
        return geometry_mask([geom], out_shape=shape_, transform=tf, invert=True)

    corridor, reference, zone = mask(zones.corridor), mask(zones.reference), mask(zones.zone)
    changed, valid, delta = changed_pixels(before, after)
    changed = drop_small_patches(changed, zone)

    n_corridor = int(corridor.sum())
    valid_share = float((valid & corridor).sum() / n_corridor) if n_corridor else 0.0
    if n_corridor == 0 or valid_share < MIN_VALID_SHARE:
        return SpanChange(zones.span_id, False, valid_share, None, None, None)

    in_corridor = changed & corridor
    ref_valid = valid & reference
    residual = float(np.nanmedian(delta[valid & corridor]))
    if ref_valid.any():
        residual -= float(np.nanmedian(delta[ref_valid]))

    with np.errstate(invalid="ignore"):
        bare = in_corridor & (after[1] < BARE_NDVI_MAX)
    return SpanChange(zones.span_id, True, valid_share, float(in_corridor.sum() * PIXEL_M2), residual,
                      pixels_geom(in_corridor, tf), float(bare.sum() * PIXEL_M2), pixels_geom(bare, tf))


def pixels_geom(pixels: np.ndarray, tf) -> MultiPolygon | None:
    """The outline of the True pixels of a raster with affine transform `tf` (EPSG:32635), in EPSG:3067."""
    if not pixels.any():
        return None
    polys = [shape(g) for g, v in shapes(pixels.astype(np.uint8), mask=pixels, transform=tf) if v == 1]
    merged = _reproject(unary_union(polys), _TO_3067)
    return merged if isinstance(merged, MultiPolygon) else MultiPolygon([merged])
