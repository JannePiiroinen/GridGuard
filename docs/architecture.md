# GridGuard: architecture

The architecture as prose, the engine's formulas, and **the contract between the two areas: the data
model and the API.** Source: the Atlas document `CASSINI-2026-TOTEUTUSSUUNNITELMA` v2 (25.11.2026),
sections 3 to 6, and the decisions of 26.11.2026 (T12 readiness levels, T13 EU space signals) in
[`DECISIONS.md`](DECISIONS.md). From the first commit on this file is the contract the code follows; a change to it
follows [`CLAUDE.md`](../CLAUDE.md) (a line "Muutos sopimukseen:" in the Atlas thread and on the code
channel, a pull request of its own; Janne builds to it, nobody waits for an OK, decision T41).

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
2. **The change layers (decisions T17, T40).** Every free overpass is compared as it arrives: Sentinel-1 per pass at 10 m, each relative orbit on its own, against each pixel's own normal (the per-pixel baseline below), a change kept when it repeats on consecutive passes; Sentinel-2 per clear scene in the snow-free season against the pixel's own normal for the time of year, `unchecked` in winter. Each pass updates the span's event in place. Built first on 27.11., and kept only to measure the explanation rate: Sentinel-2: the summer (June to August) median moisture index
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

The database is the seam between the areas: the engine writes spans, observations, explainers,
events and the events' before and after images; the API reads them and writes field reports and
actions.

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
- **Readiness level (decision T12):** `normal`, `disturbance`, `exceptional`, set by a person and never
  inferred. Each level has its own row of parameters: the price of a miss L, the capacities C_h and
  C_a, the trust ρ of an explainer next to a critical span, and the visit cost k. The threshold weighs
  the false visits (N · P(S ≥ τ) · k, within the capacity) against L; at a higher level L grows and τ
  falls. The exact form is fixed in the engine with tests.
- **Explainers at a raised level:** at `disturbance` and `exceptional` an explainer next to a critical span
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
- **The per-pass radar as built (28.11., decision T40, `overpass.py`):** each pass is compared with the same
  pixel, orbit and ground state a year earlier (a fixed several-year normal raised nearly every span, because the
  right-of-way grows and old clearing counts as new); like-for-like ground over the whole line in the same pass is
  subtracted first; per span part (the corridor, the strip beside it) the mean is standardised by its own
  baseline and prewhitened; a two-sided CUSUM per orbit and polarisation (drift 1, threshold 10) accumulates the
  evidence; a part is in alarm while two orbits are. Measured on the demo line over 1.23 years: beside the
  corridor 1.8, in it 7.4 raised quiet parts per 100 km a year. The radar raises alone with that rate as p.
- **Terrain (decision P2):** from MML's open 2 m elevation model and topographic database: a span whose
  corridor is mostly water or radar shadow or layover for the orbits used is `unchecked`; the visit
  cost per span comes from the walk time from the nearest car road, with water and bog flags.
- **Fault window (decision T23, only after Saturday's gate):** a fault record's distance and its
  uncertainty from the measuring station are mapped onto spans along the line; the spans in the window
  are ranked by the weather at the fault time, unexplained change, tree height within reach of the
  conductors (decision T24, with the data's age), access and field reports. At `disturbance` and `exceptional`
  a fault with no weather cause next to unexplained change rises, never with a claim about intent.
- **Imagery rule:** order an image first if i / n < q · k, where i is the image's price, n the
  residuals in the same image, q the share of cases an image settles, and k the visit cost at the
  current level.
- **How a paid ICEYE image is ordered and how long it takes** (Petri's research of 28.11.2026 from ICEYE's public
  documentation: docs.iceye.com Tasking API and Getting started, sar.iceye.com product specification 6.0.6,
  iceye.com/tasking, ICEYE's blog on Tactical Access; not checked against a contract, the prices are not public):
  - The Tasking API needs a signed customer agreement; there is no test instance for developers.
  - A task is a point (WGS 84) with an imaging window (at least 24 h wide, at most 14 days ahead) and an imaging mode;
    optional: incidence angle, look side, pass direction, exclusivity, priority, AOI radius. A span or a substation
    is a point and a radius.
  - States: `createTask` checks syntax, contract and budget at once; after about 20 minutes the scheduler sets
    ACTIVE or REJECTED; FULFILLED when the products can be downloaded. A webhook (Notifications API) reports them.
    A rejection can be retried with a wider window or angle, look side and direction ANY, a smaller radius, or
    priority COMMERCIAL instead of BACKGROUND.
  - Time to an image: approval about 20 min; acquisition somewhere in the window (COMMERCIAL: ICEYE commits, the
    target is fixed at least 12 h before, reliability over 90%; BACKGROUND: only on spare capacity, no commitment);
    delivery 3 h or 8 h after acquisition (COMMERCIAL) or 24 h (BACKGROUND), in practice often under 4 h.
  - Tactical Access: a reserved pass, targets set under 40 minutes before it, delivery under 1 to 3 hours; a
    subscription for large yearly volumes, designed for defence and intelligence customers.
  - ICEYE's Catalog API searches its archive (about 60,000 SAR images) for a reference image of the same place.
  - In GridGuard: the "order image" option shows the expected time by tier, never "now": a check (COMMERCIAL,
    3 h delivery after an acquisition in the next window) and urgent (the next reserved Tactical Access pass, only
    if the operator or an authority has that subscription). Until there is an agreement the order runs through a
    mock adapter with the same state machine and the times of these tiers, shown as accelerated and simulated
    (backlog P-18); ICEYE's open data collection can stand in for the image, marked as such.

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

Fixed in the first hour on 27.11.2026 (decision T35) from Janne's proposal, with Petri's five refinements.
Enum values are English in code and in the UI. Geometries are stored in EPSG:3067 and served in
EPSG:4326. Every data table carries `simulated` (bool), shown wherever the row is shown. Readable ids
(`S-014`, `T-147`) are built deterministically from the line and the tower numbers, so a rerun of the
engine gives the same ids and field reports stay attached to their spans. A demo area with several lines puts
the line's code in the id (`S-HN-001`, `T-NR-065`, decision T43).

| Table | Fields |
|---|---|
| `line` | line_id, voltage_kv, geom, simulated |
| `tower` | tower_id, line_id, number, geom, simulated |
| `span` | span_id, line_id, tower_a, tower_b, geom, voltage_kv, criticality, criticality_simulated (bool; the operator's weight is simulated in the demo while the span is real), corridor_geom, reference_geom, water_share (0-1), wet_ground (bool, bog or wet ground), radar_visible (bool), walk_min_from_road, visit_cost_eur, next_free_pass_at, next_free_pass_mission (`S1`, `S2`), simulated |
| `observation` | obs_id, span_id, layer (`terrain`, `structure`, `signal`, `grid`), source, t_start, t_end, magnitude, area_m2, geom, simulated |
| `explainer` | exp_id, kind (`forest_use_declaration`, `completion_declaration`, `field_parcel`, `building_permit`, `soil_extraction`, `peat_production`, `road_work`, `weather`, `lightning`, `planned_outage`, `radd`, `operator_worklist`), geom, valid_from, valid_to, source, version, simulated |
| `event` | event_id, span_id, obs_id, layer (`terrain` a change; `structure` from 28.11. the state of the operator's right-of-way, P-17), state (`explained`, `unexplained`, `unchecked`), exp_id, explanation_rejected (list of `wider_than_declared`, `before_declaration`, `different_kind`; empty when none), p, score, queue (`maintenance`, `hybrid`, `none`), level, recommended_action (`wait_free`, `image`, `visit`), action_costs (json `{"<action>": {"eur": <price>, "delay_h": <hours until known>}}` for each of `wait_free`, `image` and `visit`; from 28.11. `image` also carries ICEYE's commercial tier (`tier`, `earliest_h`, `approval_min`, `window_h`, `delivery_h`) and a key `image_urgent` its Tactical Access tier (`eur` null, `delay_h`, `tier`, `available`), from `data/cost_params.json` `image_tiers`), wait_free_until, wait_delay_h, first_seen_at, last_pass_at, passes_agreeing (decision T40: when the change was first seen, the latest free overpass that compared the span, and how many consecutive passes agree; empty for a layer not compared per pass), created_at, simulated |
| `event_image` | event_id, kind (`true_colour`, `radar_vh`, and from 28.11. `change` (the changed pixels and the index drop), `false_colour` (shortwave infrared), `scene_true_colour` (the best single clear scene), `orthophoto` (MML's open orthophoto), and from 28.11. evening `superres_sim` (decision T58: the clearest scene interpolated to 2.5 m pixels, standing in for a super-resolution model such as SEN2SR, whose detail the team measured no closer to the ground than that, T28; always `simulated`, enforced by a check; `gg-superres`, `python -m ggengine.superres`)), role (`before`, `after`), source, taken_from, taken_to (the period the image is made from), bounds (the footprint), width_px, height_px, png (at most 2 MB), png_sha256 (computed by the database), attribution, created_at, simulated; one row per event, kind and role, deleted with the event; written by the engine for unexplained events so the control room compares before and after offline (decision T36); not in the ledger, the hash stands for the image |
| `field_report` | report_id, client_id (UUID made on the phone; unique, so an offline sync never stores a report twice), event_id, tower_id, result (`confirmed`, `rejected`, `no_access`), note, geom, position_source (`tower_number`, `galileo`, `gnss`, `simulated`), position_quality (json: source, accuracy_m, osnma `verified`, `failed` or `unknown`), reported_at (device), received_at (server), simulated |
| `cost_params` | level, visit_dedicated_eur, visit_piggyback_eur, image_eur, miss_eur, explainer_trust, capacity_maintenance, capacity_hybrid, km (one row per level) |
| `readiness` | readiness_id, level (`normal`, `disturbance`, `exceptional`), set_by, set_at, reason |
| `outbound` | out_id, ledger_seq, channel (`kineis`), payload_hex, sent_at, status (`queued`, `sent`, `failed`), simulated |
| `action` | action_id, event_id, action (`route`, `order_image`, `dispatch`, `wait_free`, `dismiss`; a dismissal always has a reason, decision T38; from 28.11. evening `accept`, "No action: known site", decision T56, migration 008), set_by, set_at, reason, level (the readiness level it was decided under), simulated. Append-only: a changed mind is a new action, and the latest one counts |
| `image_order` | order_id, event_id, action_id (the `order_image` action that chains it), tier (`commercial`, `tactical_access`), provider (`iceye`), target (a point in EPSG:3067), radius_m, created_at, speedup, approve_after_s, acquire_after_s, deliver_after_s (the plan, accelerated), window_start, window_end (the imaging window as ICEYE would set it), outcome (`active`, `rejected`), rejected_reason, simulated. Append-only; the state (`created`, `active`, `rejected`, `fulfilled`) is read from the plan at the time asked, so nothing runs in the background (backlog P-18) |
| `ledger` | seq, kind (`event`, `field_report`, `readiness`, `outbound`, `action`), ref_id, payload (json), prev_hash, hash, created_at |
| `engine_run` | run_id, command (`gg-events`, `gg-layers row-watch`, ...), version (`scripts/gg-version` of the checkout that ran it, `unknown` when git could not tell), started_at, finished_at, simulated. One row when an engine command that writes to the database finishes; a failed run writes none (decision T46, `db/migrations/007_engine_run.sql`) |

- **One tamper-evident chain:** `ledger` replaces the separate `prev_hash` and `hash` of `event`,
  `field_report` and `readiness`. Rows are appended only through one database function,
  `ledger_append(kind, ref_id, payload)`, which takes a lock, reads the last hash and writes
  `sha256(prev_hash || material)` over the canonical JSON text of the sequence number, kind, row id, UTC
  time and payload. Triggers call it on every insert, update and delete of `event`, `field_report`,
  `readiness` and `outbound`, and on every insert of `action`, so neither the engine nor the API computes a hash or reaches into the
  other's code. The ledger is append-only. `GET /log/verify` returns `ledger_verify()` (`checked`,
  `first_bad_seq`, `head`). The schema is in `db/` (see `db/README.md`).
- **Data age** is computed in the query from the observation's end time, never stored.
- **Several field reports per event** are kept, so two crews' different answers both stay.
- **Line weather** (the morning list's symbol row, if Janne chooses it) needs no table of its own: it is
  composed from the span's latest event, its next free pass, the position quality and the data age.
- **Removed on 27.11.2026 (decision T31):** the table `grid_fault` and the observation source for public
  reports; both are roadmap items.

## The API (contract)

| Route | Returns |
|---|---|
| `GET /spans?bbox=` | spans for the map, with the terrain fields and the next free pass |
| `GET /explainers?bbox=&kind=` | every register entry the engine checks a change against, as GeoJSON for the map: `exp_id`, `kind`, `source`, `valid_from`, `valid_to`, `simulated`; each geometry simplified to 2 m for drawing only (the engine matches on the full geometry). Read-only; added 28.11. for the autodemo's register walk |
| `GET /events?state=&queue=&since=` | events |
| `GET /queue/maintenance`, `GET /queue/hybrid` | the ordered list, each with its reason, data age, recommended action and price; `?level=` previews the list at another readiness level without changing it |
| `GET /readiness` | the current readiness level, who set it, when and why |
| `POST /readiness` | a person sets the level, with a reason; the change is appended to the ledger |
| `GET /events/{id}` | from 28.11. evening also `site_watch`: the engine's site-watch rule (`min_new_px`, `pixel_m2`, `min_new_m2`, `min_orbits`, `persist_need`, `persist_window`, `accepted_days_after_decision`), mirrored from `engine/src/ggengine/rowstate.py` so the control room can say the threshold (T56). The reasoning: layers, explainers and why an explanation was rejected, p, score, data age, when the change was first seen, the latest free overpass and the passes that agree, the next free overpass and when its result is known, the options with their prices and delays |
| `POST /events/{id}/action` | `route`, `order_image`, `dispatch`, `wait_free`, `dismiss` ("nothing there", the reason required) or `accept` ("No action: known site": what is there becomes the site's accepted state, T56), with who and why; appended to `action` and the ledger. The false alarm rate is counted from the dismissals only; an accepted known site is not a false alarm. A dismissed or accepted finding leaves the queue and comes back when `first_seen_at` is later than the decision (`changed_since_dismissed`, the name kept for both) |
| `GET /tasks` | the field engineer's tasks: the events whose latest action is `route` or `dispatch`, each with only the place, the towers and what to check |
| `POST /events/{id}/image-orders` | order a paid image through the mock adapter: `tier` (`commercial`, `tactical_access`), who and why; writes an `order_image` action and an `image_order`; Tactical Access is rejected unless the event's `action_costs.image_urgent.available` is true |
| `GET /events/{id}/image-orders` | the event's orders, newest first, each with its state now and its timeline (`created`, `active` or `rejected`, `acquired`, `fulfilled`) |
| `POST /reports` | a field confirmation (idempotent by `client_id`) |
| `GET /log/verify` | the ledger's verification |
| `GET /cost` | cost per km per year with the given parameters: `level`, `findings_per_100km_year` (what stays unexplained and reaches a person; default 18, decision P8), the shares of those settled at no cost `desk_share` and `wait_free_share` and on a planned route `route_share` at `route_eur` (default 0, the worst case, and the level's piggyback visit), the rest by the imagery rule with n = 1 (`image_eur`, `visit_eur`, `image_settles_share`); `worst_case_per_km_year_eur` beside it; the free screen and the registers cost nothing |
| `GET /stats/explained` | the explanation rate as two numbers (decision T32): `all_open_data`, `without_operator_project`, the sample size and how it was measured |
| `GET /health` | `mode` (`online`, `isolated`: whether the box can open a connection to `HEALTH_PROBE_HOST`; `null` when no probe is set), `data_age_h` and `last_sync` (from the newest observation's end), `pending_reports` (field tasks sent out with no report since), `readiness`, `ledger_head` (the first 12 hex of the last hash), `alert` (`channel`, `state`: `queued`, `sent`, `none`), and `status`, `db`; from 28.11. `version` (the API's `GG_VERSION`, `unknown` when not set) and `engine` (`command`, `version`, `finished_at` of the newest `engine_run` row whose command is `gg-events`; `null` when there is none or the table is missing), decision T46 |

## The control room's version and autodemo (decisions T46, T47)

**The version on every screen (T46).** Two people building two stacks must see at a glance whether their screens
show the same code and the same data.

- Under the GridGuard name on every page (the morning list, an event, the cost calculator, the field view) two
  short lines: the code, `#55 1a2b3c4` (the stack's `GG_VERSION`), and the data, `data #55 · 28.11. 14:02` (the
  engine's newest `gg-events` run from `GET /health` `engine`: its version and when it finished). A tooltip says
  which is which.
- The code's version comes from `scripts/gg-version` when the stack is built:
  `GG_VERSION="$(scripts/gg-version)" docker compose up -d --build`. Compose passes it to the API (`GET /health`
  `version`) and the web (`window.GRIDGUARD_CONFIG.version` in `config.js`, written by `web/40-config.sh`).
- `unknown`, a `-dirty` version or an `engine` of `null` is shown in the alert colour: a version that cannot be
  told is never shown as a clean one (the product's own rule, T35).
- The version names the pull request that made the commit on `main` (`#55`) and the commit; a branch before its
  merge shows the commit only. After each rebuild a coder says the version on the code channel.

**The autodemo (T47).** A Play button in the morning list's header (`▶ Demo`) walks the funnel by itself on the
stack's own data, so a judge, a mentor or the stage sees the process without anyone clicking. A person can stop it
at any moment and go on with the mouse.

- **Read-only.** The autodemo never writes: no decision, no image order, no dismissal, no readiness change. It
  calls GET routes only (Log verify is `GET /log/verify`). An option is highlighted, never clicked.
- **Its numbers are the stack's.** Every number in a caption is read from the API at that moment, never typed
  into the script, so a caption cannot show what the stack does not have; a simulated row keeps its badge.
- **The presenter steps, the person takes over.** The arrow keys (and a presenter's clicker, which sends Page Up and
  Page Down) step back and forth, Home and End go to the first and the last step, Space pauses and resumes the
  clock; the same buttons are on the caption bar, and a click on a progress segment jumps to that step. Each step
  sets its whole view, so stepping back shows the same as going forward. Stop, Esc, or any click or wheel on the
  page outside the caption bar stops the demo and leaves the page as it is to explore (on an event, that event's
  own page); Play starts again from the first step.
- **Pace.** About 8 seconds a step, the register walk, the image step and the closing longer, about two and a half minutes in all (the
  stage demo's slot is about 80 seconds and has its own click path). A caption bar at the bottom shows the step's
  text, step n of N, Pause and Stop. Captions are in English.
- **Steps**, each skipped when the stack has nothing for it:
  1. The map flies from all of Finland to every line. "GridGuard watches {lines}: {spans} spans, {km} km. Every
     free Sentinel-1 pass is compared the moment it arrives; the next one is in {h} h."
  2. The "This pass" rows light up one by one. "Right now {changed} spans show a change. Open registers explain
     {explained}, later passes no longer raise {retired}, and {queued} reach a person."
  3. Every open register on the map (`GET /explainers`; skipped when the service has no such route): all of them
     along the lines, then the view zooms to where most kinds of register meet the line and each register lights
     in turn. "Each change is checked against the open registers: {entries} entries from {n} registers", then per
     register "{count} {register} from {publisher}" and what it can explain; a simulated register says so.
  4. One explained span far from any finding (a forest-use declaration when there is one): the declaration's area
     and the change inside it are drawn, with the declaration's id and validity and the change's dates. "Most
     change has a reason. A {register} from {publisher} covers this one: the change lies inside it, came after it
     and is the kind it declares."
  5. The top card of the queue is highlighted. "A person sees only what no one can explain: {queued} findings,
     each with its cheapest next step."
  6. That card's event opens. "{span}: {label}. First seen {first_seen_at}, {passes_agreeing} passes agree."
  7. Look closer, calmly (about 30 seconds): MML's aerial photo first, framed 110 m on either side of the observed
     change so what stands beside and under the line is in view on any screen; then the true-colour comparison of
     the same window with the before and after line moving slowly across it and back; then each other kind of image
     for about a second; then the experimental super-resolution view (T58), said as simulated and with the team's
     measured result; then the aerial photo again. The caption changes with each part.
  8. Every free measurement on the span, side by side, with the event page's own verdict for each: "{n} free
     measurements on this span: {raised} raised it, {also} more see a change and {quiet} see none."
  9. The reasoning. "Checked against every register: {what of each register touches the span}", and why none
     explains it.
  10. A person decides: the options one by one ("The next free look in {h} h at no cost, an ICEYE image in about
      {delay_h} h or a crew in about {delay_h} h"; hours, never days, T40; no prices, PR 58), then "No action: known
      site", held longer: "For a site everyone knows, such as this yard, a person presses No action: known site.
      What is there now becomes its normal: no crew, no image, and not a false alarm." (T56)
  11. Quiet until something moves (T57): the known site the site watch raised again with the largest growth (on the
      demo data S-NR-041) opens on its aerial photo with the new metal in red. "{span} is a known site too: its
      summer is its accepted normal, and pass after pass it stayed quiet. From {first_seen_at}, {area} m2 more metal
      stayed, seen on {passes} passes since." Then: "The same site does not alarm on every pass. It comes back only
      when clearly more metal stays: at least {min_new_m2} m2 more, held on {min_orbits} orbits, as when containers or
      wrecks are brought in." The scrapyard is never said to have crossed a threshold: it is in the queue because no
      person has accepted it yet.
  12. Log verify runs. "Every decision is chained in a tamper-evident log: {checked} links verified."
  13. An event with `changed_since_dismissed`, if any, opens. "Dismissed, then changed again: the site watch
      brings it back."
  14. The whole grid (T59): the map rises from the demo lines to Fingrid's grid as OpenStreetMap tags it
      (`web/data/grid.geojson`), which lights up. "Today {lines}, {km} km. The same free passes cover all {grid_km}
      km of Fingrid's grid as OpenStreetMap tags it: by ESA's published plans a free look every {gap_h_median} h at
      the median, within {gap_h_p95} h on 95% of it." (`web/data/coverage.json`, written by `python -m
      ggengine.gridweb` from gg-coverage's measured result; no new request.)
  15. The closing card over the grid: "Every free pass compared. The known explained away. Only the unexplained
      reaches a person." with the stack's own counts (km watched, register entries checked, spans with a change,
      findings for a person) and the attributions; the caption says "Your turn".
- **The short tour** (`?tour=short`, 28.11. evening): the pitch's video must fit two minutes (a one-minute intro and
  the video in the three-minute pitch). The same steps faster, without steps 5 and 6 (the queue card and the
  finding's title: step 7 names the span), the other image kinds in step 7, and step 13; the registers say who
  publishes each but not what it explains. About 118 seconds. A frame step spots its target at once and holds the
  caption bar where it is while the frame scrolls (`scrollThenSpot`, `S.holdBar`), and no step resets the image view
  when it is left: both made the bar jump or the image flash blank between steps. The hosted demo plays
  the long tour; `node scripts/record-autodemo.mjs --url "http://localhost:8080/?tour=short"` records the short one.
- The event's page opens in a frame above the morning list (`web/autodemo.js`), so the walk never reloads the page;
  `?autodemo=1` in the address starts it on load. `node scripts/record-autodemo.mjs` records one run as a 1920 x
  1080 MP4 (headless Chrome and ffmpeg) for the stage demo's recorded fallback; rerun it after any change to the
  control room.
- **The morning list's count.** An `unexplained` event with `queue` `none` was raised by an earlier run that a
  later run no longer raises (taken out of the queue, kept in history). The "This pass" rows show it apart, for
  example "Unexplained 9: in a queue 6, no longer raised 3", so the count a person acts on is the queue's.

## Decided in the first hour (decision T35)

- English enum values; one ledger appended through one database function; data age computed, not
  stored; readable deterministic ids; the client-made report id for offline sync; the explanation rate
  in a route of its own; the health fields above; the span's terrain fields and next free pass.
- The database image: Janne's Dockerfile on the official PostgreSQL image with PostGIS from the Debian
  packages, native on arm64 and amd64. The multi-arch `imresamu/postgis:17-3.6`, pulled and smoke-tested
  on Petri's machine on 27.11., is the fallback.

## Still open

- The readiness level (T12): whether events are recomputed when a person changes the level, or the
  queues are computed per level on request.
- The Kinéis alert (T13, decided by T49 on 28.11.): the API writes the `outbound` row, simulated, when the box
  turns isolated: 16 bytes (11 bytes of alert fields and the first 5 bytes of the ledger head; the full SHA-256
  anchor over three messages), `channel` `kineis`, `simulated` true, shown on the control room's alert chip. No
  kit is used at the event; a real Kinéis send is on the roadmap. Built 28.11.: one row each time the probe turns
  from not isolated to isolated (a background check every 15 s, so no screen needs to be open), `status` `sent`
  with `sent_at` now, `ledger_seq` the head it anchors. The 11 alert bytes, big-endian: message type (1 = the box
  turned isolated), the time as 4 bytes of Unix seconds, the readiness level (0 normal, 1 disturbance, 2
  exceptional), unexplained events (2 bytes), field tasks waiting for a report (2 bytes), the data's age in hours
  (1 byte, 255 when older or unknown).
- Galileo on the field device (T13): a web page gets only a position and its accuracy, not the
  constellation or the OSNMA status, so in a browser field view `position_source` is `simulated` for
  Galileo and the tower number stays primary; the OSNMA check is on the roadmap (T51, replacing the recording of T31).
- Fingrid's detection requirement (2 x 2 x 1 m at 95%): if the coverage guarantee is taken in after
  Fingrid's answers, a `coverage` table (span, size class, last covered at, sensor, detection
  probability) is added in a contract change of its own.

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
