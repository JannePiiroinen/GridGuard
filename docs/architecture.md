# GridGuard: architecture

The architecture as prose, the engine's formulas, and **the contract between the two areas: the data
model and the API.** Source: the Atlas document `CASSINI-2026-TOTEUTUSSUUNNITELMA` v2 (25.11.2026),
sections 3 to 6, and the decisions of 26.11.2026 (T12 readiness levels, T13 EU space signals) in
[`DECISIONS.md`](DECISIONS.md). From the first commit on this file is the contract the code follows; a change to it
follows [`CLAUDE.md`](../CLAUDE.md) (a line "Muutos sopimukseen:" in the Atlas thread, the other
person's OK, a pull request of its own).

Status: **proposal**, fixed by Petri and Janne together in the first hour on Friday 27.11.

## Stack (proposal, decision T4)

Python and FastAPI, PostgreSQL with PostGIS, a MapLibre map, Docker Compose. Data from the Copernicus
Data Space Ecosystem (openEO or Sentinel Hub, free quotas) and MML's open interface (OGC API Features,
a free API key, ETRS-TM35FIN EPSG:3067 supported, so buffers are computed in metres). The Kinéis
satellite IoT kit shared at the venue carries the out-of-band alert (decision T13).

## The flow

1. **Lines and spans.** MML's lines (feature class 22311, power line) and towers (22392, high-voltage
   tower) for one 20-50 km section. A span is the line between two towers. Each span gets a corridor
   buffer and a reference strip beside it.
2. **The change layers (decision T17).** Sentinel-2: the summer (June to August) median moisture index
   (NDMI from B8A and B11, 20 m, scene classes 4 and 5) of two summers; a pixel has changed when the
   index falls at least 0.12 and ends at most 0.35 on ground that was vegetation; patches under 0.12 ha
   are dropped. Sentinel-1: 10 m GRD per pass from two orbits kept apart (ascending 160, descending 51)
   with per-pixel normals (decisions T18 and P1, below); the monthly-mosaic stand median is the
   fallback and cross-check. Change areas and their size; water is unchecked.
3. **Explainers.** The open inventory below and the operator's own clearing and work list (decision
   T22, simulated in the demo), each with its validity window, matched to the change pixels with a
   10 m positional tolerance. A public report (decision T26) raises a span, never explains.
4. **Events.** Each residual gets its probability, score, state and queue under the readiness level a
   person has set; each event is a link in the hash chain.
5. **The service.** The API serves spans, events, both queues, an event's reasoning, the cost, the log's
   verification and the health (online or isolated, the data's age).
6. **The UI.** The map with spans and events by state, the morning list, an event's reasoning, the
   field view that works offline, the cost calculator, the status and data-age indicator.
7. **Isolation.** The same Docker Compose runs on a laptop with no network; the demo shows it. When
   the network is cut, the alert and the log's anchor leave through the Kinéis kit (16 bytes a
   message).

The database is the seam between the areas: the engine writes spans, observations, explainers and
events; the API reads them and writes field reports and actions.

## The engine

- **Residual:** m = Δ(corridor) - Δ(reference strip), where Δ is the log-ratio of the radar
  backscatter between two dates. Wide weather change cancels out.
- **A layer's probability:** p_k(m) = P(residual ≥ m | the peacetime baseline), from the empirical
  distribution over the same area's spans. A large change gets a small p.
- **Score:** S_j = Σ_k ln(1 / p_k(m_k)).
- **False alarm rate:** with continuous independent layers, P(S ≥ τ) = e^(-τ) · Σ_{i<K} τ^i / i!
  (the exact Gamma tail). In the 0/1 model, the sum over all layer combinations whose score exceeds τ.
  The threshold is chosen from N · P(S ≥ τ) ≤ C_a.
- **Consequence:** an alarm goes to the hybrid queue if S_j + ln(c_j / c̄) ≥ τ, where c_j describes the
  consequence (a cross-border line, the distance to the conductor, the change's area, and the
  operator's own weight for how far a fault on the span would spread). The engine reads c_j from
  `span.criticality` and never computes the spreading itself (decision T15); in the demo it is
  simulated.
- **Maintenance queue:** single-layer residuals near the line, ordered by c_j · (1 - p_k); C_h of them
  a week.
- **Fuse:** if more than a share q of an area's spans light up in the same window, the area is marked
  unchecked.
- **A disturbed explainer blinds, it does not explain:** an abnormal explainer sends the residual to
  unchecked, never to explained.
- **Readiness level (decision T12):** `normaali`, `hairio`, `poikkeus`, set by a person and never
  inferred. Each level has its own row of parameters: the price of a miss L, the capacities C_h and
  C_a, the trust ρ of an explainer next to a critical span, and the visit cost k. The threshold weighs
  the false visits (N · P(S ≥ τ) · k, within the capacity) against L; at a higher level L grows and τ
  falls. The exact form is fixed in the engine with tests.
- **Explainers at a raised level:** at `hairio` and `poikkeus` an explainer next to a critical span
  lowers the residual by ρ instead of explaining it, and a spike of new declarations along the line is
  itself an observation. Only the time and place of a declaration count, never who filed it.
- **Per-pixel baseline (decision T18, a method to be measured on Friday evening):**
  1. *Input:* Sentinel-1 IW GRD, gamma0 terrain-corrected, VV and VH in dB, from 2017 on. History
     from CDSE's Sentinel-1 IW Monthly Mosaics (20 m, weighted mean of both orbits, every month from
     2014-10 at the line), read per polygon through the Sentinel Hub Statistical API (about 1 PU a
     polygon; the free tier is 10,000 PU a month); raw 10 m GRD, one relative orbit at a time, only
     for recent months (ascending 58, 87, 160; descending 51, 153; Sentinel-1C and 1D included).
     openEO is the fallback but offers only sigma0.
  2. *Normal per pixel and month:* the median and the spread (MAD) of each pixel for each calendar
     month over clean years, leaving out pixels already marked as changed (declarations, RADD
     Europe, Global Forest Watch loss).
  3. *Weather state:* FMI's 1 km daily grid (public S3 bucket `fmi-gridded-obs-daily-1km`, NetCDF:
     Tday, Tmin, Tmax, RRday, Snow, 1961 on) and FMI WFS hourly gusts mark each acquisition: frozen
     when Tmax is at most 0 °C on the day and the two days before; wet snow when snow depth is above
     0 and Tmax above 0 °C; rain when RRday is at least 5 mm in the 24 hours before; wind when a gust
     reaches 15 m/s. Frozen and thawed acquisitions get their own normals, the way RADD Europe uses
     ERA5-Land temperature. A flagged deviation is explained by weather or left unchecked, never
     counted as change. Fallback without an account: ERA5-Land through Open-Meteo (non-commercial).
  4. *Anomaly:* z = (value - median) / (1.4826 · MAD) per pixel; the median z of the reference strip is
     subtracted per acquisition, so a change of the whole area (snow, rain) cancels out. This is the
     residual of the flow above, computed per pixel.
  5. *Change:* VH z at or below -k in n consecutive acquisitions (k about 2 to 3, n about 2 to 3,
     chosen on the reference set); the first acquisition gives the date, later ones raise the
     confidence. The alternative measured beside it is RADD's published rule (Reiche et al. 2021):
     forest and non-forest Gaussians per pixel, Bayesian updating, an observation counts above a
     non-forest probability of 0.75, low confidence above 0.85, high above 0.975; minimum area
     0.1 to 0.2 ha.
  6. *To spans:* the share and area of changed pixels in a span's corridor buffer give m_k for the
     score above.
  7. *Measured against* the reference set: harvests confirmed by a Sentinel-2 moisture-index drop
     and Global Forest Watch loss, plus stable forest as controls. Kept only if it separates better
     than the two-date pair; the result is reported as it falls.
- **Measured in exploration, night 26.-27.11. (decision P1):** RADD's plain rule (VH low three times in
  a row) finds only 22% of the reference harvests here, because a Finnish clear-cut is darker than
  forest in spring and early summer (and in wet snow) but brighter in September to November. The rule
  that worked is a season-signed per-pixel score with month weights chosen leaving the evaluated stand
  out, two orbits kept apart, normals per pixel for thawed, frozen and wet-snow acquisitions, and the
  span measure as the share of pixels over the threshold (0.1 ha minimum): 81% of 27 harvests at 10%
  false alarms per forest stand-year (leave-one-out interval 63-96%), against 63% for the monthly-mosaic
  stand median. Alerts come mostly in March to June. Cost for the whole 44 km line: about 320 PU once
  for the three-year normal and 106 PU a year. Measured again with Friday's engine.
- **Terrain (decision P2):** from MML's open 2 m elevation model and topographic database: a span whose
  corridor is mostly water or radar shadow or layover for the orbits used is `tarkistamatta`; the visit
  cost per span comes from the walk time from the nearest car road, with water and bog flags.
- **Fault window (decision T23, only after Saturday's gate):** a fault record's distance and its
  uncertainty from the measuring station are mapped onto spans along the line; the spans in the window
  are ranked by the weather at the fault time, unexplained change, tree height within reach of the
  conductors (decision T24, with the data's age), access and field reports. At `hairio` and `poikkeus`
  a fault with no weather cause next to unexplained change rises, never with a claim about intent.
- **Imagery rule:** order an image first if i / n < q · k, where i is the image's price, n the
  residuals in the same image, q the share of cases an image settles, and k the visit cost at the
  current level.

## Open explainers (decision T19, inventory of 26.11.2026)

Checked for the demo line's box (lon 25.07-25.20, lat 61.88-62.29); "features" are counts in that box.
None needs an account unless marked. Licences are CC BY 4.0 unless noted.

| Source | Explains | Access | Dates |
|---|---|---|---|
| Metsäkeskus forest-use declarations | Felling (clear-cut, thinning; `FORESTDAMAGEQUALIFIER` marks damage felling) | WFS `avoin.metsakeskus.fi/rajapinnat/v1/forestusedeclaration/ows`, `v1:forestusedeclaration` | Arrival date; valid three years; not proof of harvest |
| Metsäkeskus completion declarations | Ditching, forest roads, moose damage (209 ditch lines, 13 road features, 21 stands) | Same server, `completiondeclaration_{line,point}_11_60`, `_11_70`, `_13_60`, `_13_70`, `_stand_06_16` | Arrival and project end dates |
| Ruokavirasto growing and reference parcels | Ploughing, harvest, new fields (1112 parcels) | WFS `inspire.ruokavirasto-awsa.com/geoserver/wfs`, `inspire:LandUse.ExistingLandUse.GSAAAgriculturalParcel.<year>` | Yearly, 2020-2025 |
| Ryhti building permits (SYKE) | Construction and demolition (5944 permits) | OGC API Features `paikkatiedot.ymparisto.fi/geoserver/ryhti_building/ogc/features/v1/collections/avoimet_lupa_rakennukset/items` | Decision, start, completion, demolition dates; licence not named |
| FMI open data | Storms, gusts, lightning, snow; marks radar dates disturbed by wet snow or frost | WFS `opendata.fmi.fi/wfs`, `fmi::observations::lightning::simple`, `fmi::observations::weather::simple` | Real time, long archive |
| SYKE soil extraction permits, peat areas | Known gravel, rock and peat activity (25 permits, 193 peat areas) | `paikkatiedot.ymparisto.fi/geoserver/syke_maa_ainestenottoluvat/wfs`, `.../syke_turvetuotantoalueetjajalkikaytto/wfs` | Permit periods; peat areas undated |
| Digitraffic road works, Väylävirasto projects | Road works and projects near crossings | `tie.digitraffic.fi/api/traffic-message/v1/messages?situationType=ROAD_WORK`, `avoinapi.vaylapilvi.fi/vaylatiedot/ows` | Digitraffic has no archive |
| MML topographic database | New roads, buildings, pits by feature start date `alkupvm` | OGC API Features, free key a person creates | Continuous |
| RADD Europe alerts | Sentinel-1 forest disturbance, a second opinion | Google Earth Engine asset, free account a person registers | Weekly, from 2020 |

Independent references for measuring, not explainers: Global Forest Watch tree cover loss (Hansen, yearly,
30 m) and DIST-ALERT (weekly), the European Forest Disturbance Atlas (1985-2023). Fingrid's open data has
no spatial outage or clearing data.

## The data model (contract)

| Table | Fields |
|---|---|
| `span` | span_id, line_id, tower_a, tower_b, geom, voltage_kv, criticality, corridor_geom, reference_geom |
| `observation` | obs_id, span_id, layer (`maasto`, `rakenne`, `signaali`, `verkko`), source, t_start, t_end, magnitude, area_m2, geom, simulated (bool) |
| `explainer` | exp_id, kind (`metsankayttoilmoitus`, `toteutusilmoitus`, `peltolohko`, `rakennuslupa`, `maa_aines`, `turvetuotanto`, `tietyo`, `saa`, `salama`, `suunniteltu_katko`, `radd`), geom, valid_from, valid_to, source, version |
| `event` | event_id, span_id, obs_id, layer, state (`selitetty`, `selittamaton`, `tarkistamatta`), exp_id, p, score, queue (`huolto`, `hybridi`, `ei`), level, data_age_h, created_at, prev_hash, hash |
| `field_report` | report_id, event_id, tower_no, result (`aiheellinen`, `aiheeton`, `ei_paasty`), note, lat, lon, position_source (`pylvasnumero`, `galileo`, `gnss`, `simuloitu`), position_quality, reported_at, prev_hash, hash |
| `cost_params` | level, visit_dedicated_eur, visit_piggyback_eur, image_eur, miss_eur, explainer_trust, capacity_huolto, capacity_hybridi, km (one row per level) |
| `readiness` | readiness_id, level (`normaali`, `hairio`, `poikkeus`), set_by, set_at, reason, prev_hash, hash |
| `outbound` | out_id, event_id, channel (`kineis`), payload_hex, sent_at, status, simulated (bool) |
| `grid_fault` | fault_id, line_id, station, t, distance_km, uncertainty_km, method (`impedanssi`, `kulkuaalto`), fault_type, reclose (`onnistui`, `epaonnistui`), simulated (bool); only after Saturday's gate (T23) |

The tables `readiness` and `outbound`, and the fields `level`, `position_source`, `miss_eur` and
`explainer_trust`, were added on 26.11.2026 (decisions T12 and T13); they are a proposal like the rest
until the first hour. Proposed on 27.11.2026 for the first hour: the explainer kind `oma_tyolista`
(the operator's own clearing and work list, T22, simulated in the demo); the observation source
`yleisoilmoitus` (T26, simulated); span fields `water_share`, `radar_visible` and `walk_min` (P2); the
table `grid_fault` (T23).

## The API (contract)

| Route | Returns |
|---|---|
| `GET /spans?bbox=` | spans for the map |
| `GET /events?state=&queue=&since=` | events |
| `GET /queue/huolto`, `GET /queue/hybridi` | the ordered list, each with its reason, data age and price; `?level=` previews the list at another readiness level without changing it |
| `GET /readiness` | the current readiness level, who set it, when and why |
| `POST /readiness` | a person sets the level, with a reason; the change is a link in the hash chain |
| `GET /events/{id}` | the reasoning: layers, explainers, p, score, data age |
| `POST /events/{id}/action` | `reitille`, `tilaa_kuva` or `laheta` |
| `POST /reports` | a field confirmation |
| `GET /log/verify` | the hash chain's verification |
| `GET /cost` | cost per km per year with the given parameters |
| `GET /faults/{id}/window` | after Saturday's gate (T23): the spans in a fault's distance window, ranked, each with its reasons and data age |
| `GET /health` | online or isolated, the data's age, the readiness level, and the out-of-band channel's state |

## Open for the first hour on Friday

- The enum values stay in Finnish as above, or become English (the code and the jury read English).
- Who writes `prev_hash` and `hash` for `event` (the engine) and `field_report` (the API): one shared
  hashing function in one place, so the two chains are computed the same way.
- The PostGIS image on Apple Silicon: the official `postgis/postgis` image is amd64 only and runs
  emulated on the Mac; a multi-arch image is the alternative (a dependency by permission).
- The CRS: geometries stored in EPSG:3067, served to MapLibre in EPSG:4326.
- The readiness level (T12): the API writes `readiness` from a person's action and the engine reads it;
  whether events are recomputed on a change or the queues are computed per level on request.
- The Kinéis alert (T13): the 16-byte layout (11 bytes of alert fields and the first 5 bytes of the
  log's hash, the full SHA-256 anchor over three messages), which side sends it, and what the kit at
  the venue actually offers. Until it works, `outbound` rows are `simulated`.
- The explanation rate as two numbers (T22): open data alone and with the own work list, in `GET /cost`
  or a route of its own.
- Galileo on the field device (T13): a web page gets only a position and its accuracy, not the
  constellation or the OSNMA status, so in a browser field view `position_source` is `simuloitu` for
  Galileo and the tower number stays primary.

## Threats

- **An explainer in an adversary's hands:** a forged or abnormal declaration could hide real change.
  The rule above sends it to unchecked.
- **Spans are not independent** (thaw, wet snow): the reference strip and the fuse handle wide change.
- **The log:** the hash chain makes a later edit of an event or a field report visible.
- **The demo's line is public:** the demo area is an existing section (decision T5); its criticality is
  simulated and marked, and the real residual map is not shown in public.
- **Too security-sensitive for a prize (decision T14):** the boundary is in
  [`product.md`](product.md) "What never" and is checked with the mentors on Friday evening.
- **GNSS jamming or spoofing:** the tower number is the primary location, Galileo is recorded beside
  it, and a disagreement is recorded rather than trusted.
- **Networks cut:** the box keeps working isolated, and the alert and the log's anchor leave through
  Kinéis.
- **Cascading faults (decision T15):** the operator's weight for how far a fault would spread is the
  most sensitive input. It is loaded only inside the operator's isolated box, never computed here, and
  never in this repository; the demo's weight is simulated and marked.
