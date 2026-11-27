"""Copernicus Data Space: Sentinel-2 summer medians and Sentinel-1 monthly mosaics as GeoTIFFs.

Endpoints and credentials come from environment variables only: GG_CDSE_TOKEN_URL, GG_SH_PROCESS_URL,
CDSE_CLIENT_ID and CDSE_CLIENT_SECRET (.env). Rasters are requested in EPSG:32635 (UTM 35N, within
about a metre of EPSG:3067; the Process API refuses EPSG:3067) on a 20 m grid and cached under
data/raw/. Every request has a timeout; a cached file is never fetched again.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .sources import USER_AGENT, env

GRID_M = 20.0
CRS_URL = "http://www.opengis.net/def/crs/EPSG/0/32635"
TIMEOUT_S = 180
S1_MOSAIC_COLLECTION = "byoc-3c662330-108b-4378-8899-525fd5a225cb"  # CDSE Sentinel-1 IW monthly mosaics
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

# Per pixel: the median NDMI (B8A, B11) and NDVI (B04, B08) of clear observations (SCL 4 or 5) and their count.
EVAL_S2_SUMMER = """//VERSION=3
function setup() {
  return {input: [{bands: ["B04", "B08", "B8A", "B11", "SCL", "dataMask"]}],
          output: {bands: 3, sampleType: "FLOAT32"}, mosaicking: "ORBIT"};
}
function median(v) {
  v.sort(function (a, b) { return a - b; });
  var m = Math.floor(v.length / 2);
  return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2;
}
function evaluatePixel(samples) {
  var ndmi = [], ndvi = [];
  for (var i = 0; i < samples.length; i++) {
    var s = samples[i];
    if (s.dataMask !== 1 || (s.SCL !== 4 && s.SCL !== 5)) continue;
    if (s.B8A + s.B11 > 0) ndmi.push((s.B8A - s.B11) / (s.B8A + s.B11));
    if (s.B08 + s.B04 > 0) ndvi.push((s.B08 - s.B04) / (s.B08 + s.B04));
  }
  if (ndmi.length === 0 || ndvi.length === 0) return [NaN, NaN, 0];
  return [median(ndmi), median(ndvi), Math.min(ndmi.length, ndvi.length)];
}
"""

# True colour for a person to look at: the per-pixel median of clear observations (no cloud, cloud
# shadow, cirrus, saturation or missing data) of B04, B03 and B02, stretched as sqrt(3.5 x) so dark boreal
# forest stays readable and bare ground stands out, returned as an 8-bit PNG. A pixel with no clear
# observation is transparent.
EVAL_S2_TRUE_COLOUR = """//VERSION=3
function setup() {
  return {input: [{bands: ["B02", "B03", "B04", "SCL", "dataMask"]}],
          output: {bands: 4, sampleType: "AUTO"}, mosaicking: "ORBIT"};
}
var CLEAR = {2: 1, 4: 1, 5: 1, 6: 1, 7: 1, 11: 1};
function median(v) {
  v.sort(function (a, b) { return a - b; });
  var m = Math.floor(v.length / 2);
  return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2;
}
function evaluatePixel(samples) {
  var r = [], g = [], b = [];
  for (var i = 0; i < samples.length; i++) {
    var s = samples[i];
    if (s.dataMask !== 1 || !CLEAR[s.SCL]) continue;
    r.push(s.B04); g.push(s.B03); b.push(s.B02);
  }
  if (r.length === 0) return [0, 0, 0, 0];
  return [Math.sqrt(3.5 * median(r)), Math.sqrt(3.5 * median(g)), Math.sqrt(3.5 * median(b)), 1];
}
"""

# Per pixel: VV and VH of the month's mosaic in dB, NaN where the mosaic has no data.
EVAL_S1_MONTH = """//VERSION=3
function setup() {
  return {input: [{bands: ["VV", "VH", "dataMask"]}], output: {bands: 2, sampleType: "FLOAT32"}};
}
function evaluatePixel(s) {
  if (s.dataMask !== 1 || !(s.VV > 0) || !(s.VH > 0)) return [NaN, NaN];
  return [10 * Math.log10(s.VV), 10 * Math.log10(s.VH)];
}
"""


@dataclass(frozen=True)
class Box:
    """A bounding box in EPSG:32635, snapped outward to the 20 m grid."""

    minx: float
    miny: float
    maxx: float
    maxy: float

    @classmethod
    def snapped(cls, minx: float, miny: float, maxx: float, maxy: float) -> "Box":
        def down(v: float) -> float:
            return (v // GRID_M) * GRID_M

        def up(v: float) -> float:
            return -((-v) // GRID_M) * GRID_M

        return cls(down(minx), down(miny), up(maxx), up(maxy))

    @property
    def width(self) -> int:
        return int(round((self.maxx - self.minx) / GRID_M))

    @property
    def height(self) -> int:
        return int(round((self.maxy - self.miny) / GRID_M))


class Cdse:
    """A Sentinel Hub client on the Copernicus Data Space with a cached OAuth token."""

    def __init__(self) -> None:
        self._token: str | None = None
        self._expires = 0.0
        self.requests = 0
        self.pu_spent = 0.0  # processing units billed, from each response's header

    def _bearer(self) -> str:
        if self._token is None or time.time() > self._expires - 60:
            body = urllib.parse.urlencode({
                "grant_type": "client_credentials",
                "client_id": env("CDSE_CLIENT_ID"),
                "client_secret": env("CDSE_CLIENT_SECRET"),
            }).encode()
            req = urllib.request.Request(env("GG_CDSE_TOKEN_URL"), data=body, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=60) as resp:
                payload = json.load(resp)
            self._token = payload["access_token"]
            self._expires = time.time() + float(payload.get("expires_in", 300))
        return self._token

    def process(self, request: dict, accept: str = "image/tiff") -> bytes:
        """Runs one Process API request and returns the image; retries throttling and server errors."""
        data = json.dumps(request).encode()
        for attempt in range(5):
            req = urllib.request.Request(
                env("GG_SH_PROCESS_URL"),
                data=data,
                headers={
                    "Authorization": f"Bearer {self._bearer()}",
                    "Content-Type": "application/json",
                    "Accept": accept,
                    "User-Agent": USER_AGENT,
                },
            )
            try:
                with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
                    self.requests += 1
                    try:
                        self.pu_spent += float(resp.headers.get("x-processingunits-spent") or 0)
                    except ValueError:
                        pass
                    return resp.read()
            except urllib.error.HTTPError as err:
                if err.code in (429, 500, 502, 503, 504) and attempt < 4:
                    time.sleep(2 ** attempt * 3)
                    continue
                detail = err.read()[:400].decode(errors="replace")
                raise SystemExit(f"Process API {err.code}: {detail}") from err
        raise SystemExit("Process API: gave up after retries")


def _request(box: Box, data: dict, evalscript: str) -> dict:
    return {
        "input": {
            "bounds": {"bbox": [box.minx, box.miny, box.maxx, box.maxy], "properties": {"crs": CRS_URL}},
            "data": [data],
        },
        "output": {
            "width": box.width,
            "height": box.height,
            "responses": [{"identifier": "default", "format": {"type": "image/tiff"}}],
        },
        "evalscript": evalscript,
    }


def fetch_s2_summer(client: Cdse, box: Box, year: int, path: Path) -> Path:
    """The median summer (1 June to 1 September) NDMI, NDVI and clear count, cached at `path`."""
    if path.exists():
        return path
    data = {
        "type": "sentinel-2-l2a",
        "dataFilter": {
            "timeRange": {"from": f"{year}-06-01T00:00:00Z", "to": f"{year}-09-01T00:00:00Z"},
            "maxCloudCoverage": 80,
        },
    }
    return _save(client.process(_request(box, data, EVAL_S2_SUMMER)), path)


def fetch_s2_true_colour(client: Cdse, box: Box, year: int, path: Path, res_m: float = 10.0) -> Path:
    """The summer's (1 June to 1 September) true-colour median at `res_m`, as a PNG cached at `path`."""
    if path.exists():
        return path
    request = _request(box, {
        "type": "sentinel-2-l2a",
        "dataFilter": {
            "timeRange": {"from": f"{year}-06-01T00:00:00Z", "to": f"{year}-09-01T00:00:00Z"},
            "maxCloudCoverage": 80,
        },
    }, EVAL_S2_TRUE_COLOUR)
    request["output"]["width"] = int(round((box.maxx - box.minx) / res_m))
    request["output"]["height"] = int(round((box.maxy - box.miny) / res_m))
    request["output"]["responses"][0]["format"]["type"] = "image/png"
    content = client.process(request, accept="image/png")
    if not content.startswith(PNG_SIGNATURE):
        raise SystemExit(f"{path.name}: the response is not a PNG: {content[:200]!r}")
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(path.suffix + ".part")
    part.write_bytes(content)
    part.rename(path)
    return path


def png_size(content: bytes) -> tuple[int, int]:
    """(width, height) from a PNG's header."""
    if not content.startswith(PNG_SIGNATURE) or content[12:16] != b"IHDR":
        raise ValueError("not a PNG")
    return int.from_bytes(content[16:20], "big"), int.from_bytes(content[20:24], "big")


def fetch_s1_month(client: Cdse, box: Box, year: int, month: int, path: Path) -> Path:
    """One month's Sentinel-1 IW mosaic, VV and VH in dB, cached at `path`."""
    if path.exists():
        return path
    ny, nm = (year + 1, 1) if month == 12 else (year, month + 1)
    data = {
        "type": S1_MOSAIC_COLLECTION,
        "dataFilter": {"timeRange": {"from": f"{year}-{month:02d}-01T00:00:00Z", "to": f"{ny}-{nm:02d}-01T00:00:00Z"}},
    }
    return _save(client.process(_request(box, data, EVAL_S1_MONTH)), path)


def _save(content: bytes, path: Path) -> Path:
    if not content.startswith((b"II*\x00", b"MM\x00*")):
        raise SystemExit(f"{path.name}: the response is not a GeoTIFF: {content[:200]!r}")
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(path.suffix + ".part")
    part.write_bytes(content)
    part.rename(path)
    return path
