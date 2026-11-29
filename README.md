# GridGuard

Finland's power grid runs through forests and past fields. Something changes around it every day,
and almost all of it has an ordinary explanation. GridGuard combines free satellite radar, open
registers and grid signals to show operators and field crews only what stays unexplained, and keeps
working when networks fail.

12th CASSINI Hackathon: EU Space for Peace and Resilience. Challenge 4: Resilient Finland.
Espoo, 27.-29.11.2026. Team 18.

## Built at the event

Every line of code in this repository was written during the hackathon weekend, from Friday
27.11.2026 17:00 Helsinki time. The first commit holds only documentation prepared before the event
(this README's frame, the working practice in `CLAUDE.md` and the plan in `docs/`), and no code.

## The problem

Fingrid's transmission grid is about 14,000 to 15,000 km of lines, most of it through forest and past fields. Around it the
ground changes every day: felling, farming, building, gravel pits, storage yards. Almost all of it has an ordinary,
lawful explanation, but a change in a line's right-of-way can also be a risk to the line, and nobody can look at
all of it every week. Paid satellite images and field visits cost hundreds of euros each, so the question is not
how to see more, but how to spend a person's attention and the paid looks only where no one can explain what was
seen.

## What GridGuard does

GridGuard is a cost funnel for the whole grid, run on every free satellite pass:

1. **Every free pass is compared as it arrives.** Each Sentinel-1 radar pass (through cloud and darkness, all year)
   and, in the snow-free season, each clear Sentinel-2 scene is compared with the same pixel's own normal for the same orbit, season and
   ground state, and a change is kept only when consecutive passes agree.
2. **The known is explained away.** Each change is checked against the open registers (forest-use declarations,
   field parcels, building and soil-extraction permits): where, when and what kind must all fit. Lying near a
   register entry explains nothing.
3. **A person sees only the residual** in the control room's morning list, ordered in two queues (a cheap maintenance
   queue for visits already planned, and a hybrid queue where several sources agree), each with its reason, its data
   age and the next free pass in hours. Each finding opens on its reasoning: the change in several image views,
   every free measurement on the span, every register checked and why none explains it.
4. **A person decides** between waiting for the next free look, a paid ICEYE image, a crew, "No action: known site"
   (the site's present state becomes its normal and it comes back only when clearly more appears, never counted as a
   false alarm) and "Nothing there" (a dismissal with a reason, counted as a false alarm). Nothing is paid or sent
   before that.
5. **Every change and every decision is chained** in a tamper-evident log the control room verifies on demand.

Three readiness levels (normal conditions, disturbance, exceptional conditions), set only by a person, change the
queues' capacities and how far an explainer is trusted. The field engineer's phone view shows only the place, the
towers and what to check, and works offline. When the box loses its network it says so, keeps working on the data
it has, and queues a short alert for a satellite IoT link (simulated). A span whose data is missing, too old or
disturbed is `unchecked`, never `explained`.

## How space data is used

- **Sentinel-1 GRD** (Copernicus Data Space Ecosystem): every pass over the lines at 10 m since September 2022, per
  relative orbit, compared pass by pass; the persistent metal in each right-of-way and its growth (the site watch);
  the radar view of a finding.
- **Sentinel-2 L2A** (Copernicus Data Space Ecosystem): the summer medians of a moisture index (the change measure),
  every clear scene, bare ground in the right-of-way, and the true-colour, false-colour and best-scene views.
- **ESA's published Sentinel-1 acquisition plans:** each span's next free pass, said in hours, and how often a free
  pass covers the whole grid.
- **ICEYE:** the paid radar image a person may order for what stays unexplained, through a mock adapter with ICEYE's
  published tiers and times; no image is ordered or delivered in the demo.
- **Kinéis satellite IoT:** a 16-byte alert when the box is isolated, simulated and marked so.
- **Galileo OSNMA** for an authenticated field position is on the roadmap; the field view uses the phone's own
  position and says its accuracy.
- **Not from space but beside it:** MML's 0.5 m aerial photo shows what stands at a finding; a super-resolution view of
  Sentinel-2 is shown as experimental and simulated, because the team's own test found such models see no more than
  interpolation.

## Run it

Needs Docker with Compose v2 (Docker Desktop on macOS). The stack runs natively on arm64 and amd64
and fits in well under 1 GB of memory.

```bash
cp .env.example .env
```

Set `POSTGRES_PASSWORD` in `.env` (and the same password in `DATABASE_URL`), then:

```bash
GG_VERSION="$(scripts/gg-version)" docker compose up -d --build
```

`scripts/gg-version` prints the checkout's version (`#55 1a2b3c4`: the pull request that made the commit on `main`, and
the commit); every screen shows it under the GridGuard name beside the version of the engine run that wrote the data
(decision T46). Without `GG_VERSION` the screens say `unknown`.

| Service | Address | What |
|---|---|---|
| `web` | http://localhost:8080 | The control room: the morning list, the map and each event's reasoning |
| `web` | http://localhost:8080/field.html | The field engineer's phone view; works offline after the first visit |
| `api` | http://localhost:8000/health | `{"status": "online", "db": true}` when the database answers |
| `db` | `localhost:5432` | PostgreSQL 16 with PostGIS 3 |

The map is empty until the demo line is in the database. With the stack running, in this order:

1. Load the demo line's towers and spans with the engine's grid loader. It needs
   [uv](https://docs.astral.sh/uv/) and `GG_OVERPASS_URL` and `GG_MTK_BASE_URL` set in `.env` (open
   data, no key); the downloads are cached under `data/raw/`.

   ```bash
   (cd engine && set -a && . ../.env && set +a && uv run gg-grid)
   ```

   Then the terrain of each span from the same map sheets (no account, a few seconds): the share of water
   in the corridor, wet ground, the walk from the nearest car road and the visit cost that follows from
   it. A span whose corridor is mostly water becomes `unchecked` in step 3.

   ```bash
   (cd engine && set -a && . ../.env && set +a && uv run gg-terrain)
   ```

2. Optionally, measure the Sentinel-2 summer change per span (2025 against 2026), written as
   observations. It needs a Copernicus Data Space account: `CDSE_CLIENT_ID`, `CDSE_CLIENT_SECRET`,
   `GG_CDSE_TOKEN_URL` and `GG_SH_PROCESS_URL` in `.env`; the rasters are cached under `data/raw/`.

   ```bash
   (cd engine && set -a && . ../.env && set +a && uv run gg-layers s2)
   ```

   Optionally, the radar as a second source (the same Copernicus account): fetch the Sentinel-1 monthly
   mosaics of the line once (47 months, about 126 MB, cached under `data/raw/`), then score each span
   against every pixel's own normal. The score confirms a Sentinel-2 change; it never raises an event
   alone.

   ```bash
   (cd engine && set -a && . ../.env && set +a && uv run gg-layers s1-fetch)
   ```

   ```bash
   (cd engine && set -a && . ../.env && set +a && uv run gg-layers s1)
   ```

   **Continuous monitoring (decision T40): every free radar pass compared.** Fetch every Sentinel-1 pass
   over the line at 10 m since 1.9.2022, one relative orbit at a time, with the weather of each pass
   (`GG_CDSE_ODATA_URL`, `GG_OPEN_METEO_ARCHIVE_URL` and `GG_OPEN_METEO_FORECAST_URL` in `.env`, no key;
   about 1,300 processing units the first time, then only the new passes), then compare each pass with the
   same pixel, orbit and ground state a year earlier and let the evidence of consecutive passes accumulate
   per span. Rerun both after each new pass.

   ```bash
   (cd engine && set -a && . ../.env && set +a && uv run gg-layers s1-pass-fetch)
   ```

   ```bash
   (cd engine && set -a && . ../.env && set +a && uv run gg-layers s1-pass)
   ```

   In the snow-free season the same for Sentinel-2: every clear observation since 2019 (about 75 days a season;
   about 90 processing units the first time), each pixel against its own earlier summers in the same half
   month, the day's line-wide level removed, a change kept when two consecutive clear observations show it.
   When it has run, the events take their alarm from it; the summer pair of step 2 stays the measure of the
   explanation rate.

   ```bash
   (cd engine && set -a && . ../.env && set +a && uv run gg-layers s2-scene-fetch)
   ```

   ```bash
   (cd engine && set -a && . ../.env && set +a && uv run gg-layers s2-scene)
   ```

   The state of the right-of-way: bare ground inside the operator's own opening in the newest summer, fields left
   out (a gravel pit or a storage yard is old, so change detection cannot raise it):

   ```bash
   (cd engine && set -a && . ../.env && set +a && uv run gg-layers row-state)
   ```

   Every pass after that, the site watch compares each span's persistent metal with its accepted state (the summer, or
   the 30 days after a person's decision on the finding), so a site that grows is raised again:

   ```bash
   (cd engine && set -a && . ../.env && set +a && uv run gg-layers row-watch)
   ```

   Each span's next free Sentinel-1 pass comes from ESA's published acquisition plans
   (`GG_S1_PLANS_PAGE` in `.env`, no key):

   ```bash
   (cd engine && set -a && . ../.env && set +a && uv run gg-layers s1-plans)
   ```

   How often a free pass covers the whole grid (Fingrid's lines as OpenStreetMap tags them, from the same
   cached plans; `GG_OVERPASS_URL` in `.env`):

   ```bash
   (cd engine && set -a && . ../.env && set +a && uv run gg-coverage)
   ```

   Then the explainers: the Finnish Forest Centre's forest-use declarations near the line (open data, no
   account; `GG_METSAKESKUS_WFS_URL` in `.env`) and the grid company's own work list, which is simulated in
   the demo and marked so (`data/simulated_worklist.json`).

   ```bash
   (cd engine && set -a && . ../.env && set +a && uv run gg-explainers)
   ```

3. Turn the observations of step 2 into events: each span with a change becomes an `unexplained` event
   with its probability, score, queue and the options a person chooses from, and a span that could not
   be checked becomes `unchecked`. Where the radar also looked, its evidence is added to the score. A
   change is `explained` only when an explainer's claim fits it: at least 80% of the changed area inside
   what was declared, the declaration valid when the change was seen, and the change of the declared kind
   (bare ground where a felling was declared is not). A claim that does not fit stays on the event with
   the reason. The prices and capacities come from `data/cost_params.json` (estimates
   until the operator gives its own). No account is needed; a rerun updates the events in place and
   deletes nothing.

   ```bash
   (cd engine && set -a && . ../.env && set +a && uv run gg-events)
   ```

4. Add the simulated events for the UI, each marked as simulated, on top of the loaded line. The seeds
   need the spans and say so if they are missing.

   ```bash
   db/seed.sh
   ```

5. Optionally, the before and after images of every unexplained event for the control room's
   comparison: Sentinel-2 true-colour summer medians (the same Copernicus account as step 2). Run it
   after the events exist.

   ```bash
   (cd engine && set -a && . ../.env && set +a && uv run gg-layers images)
   ```

The ports listen on `127.0.0.1` only and can be changed in `.env`. The database keeps its data in
the Docker volume `gridguard_db-data`. The schema in `db/migrations` is applied on the first start
with an empty volume; after a schema change, `docker compose down -v` deletes the volume to start over. The base map is CARTO's
Dark Matter style and needs a network; in isolated operation the map shows only GridGuard's own
layers.

## The hosted live demo

The control room runs as a live demo at https://gridguard.sunrisesoftware.app (decisions T53 to T55): a visitor's first view is the autodemo,
which walks the funnel by itself in under three minutes; a click hands the control room over, and Play starts the
tour again. `?tour=short` plays the short tour of the pitch's video (under two minutes). Decisions a visitor makes are kept for the hour: the server restores the demo database every hour. The same
stack as above, behind one origin for a tunnel (`deploy/`):

```bash
deploy/hosted.sh dump
```

```bash
GG_DEPLOY_HOST=<ssh alias> GG_PUBLIC_ORIGIN=https://<host name> deploy/hosted.sh push
```

On the server, cron runs `deploy/hosted.sh reset` every hour. `node scripts/record-autodemo.mjs` records the
autodemo as an MP4 (1920 x 1080), the stage demo's recorded fallback.

## What is real and what is simulated

On the hosted demo and the pitch's video, the data is that of the engine's run of 28.11.2026 (version #61) over two of
Fingrid's 110 kV lines (167 spans, 42 km), with observations from June 2025 to 26 November 2026.

| Real | Simulated or estimated, and marked so |
|---|---|
| The lines, towers and spans (MML's topographic database, OpenStreetMap for the lines' names and voltages) | Each span's criticality (the operator's own weight; all 167 marked simulated) |
| Every observation (1,519 rows) from Sentinel-1 and Sentinel-2 | The super-resolution view (9 images, `simulated` in the database and on screen) |
| Every event (32: 23 explained, 9 unexplained) and its reasoning, written by the engine | The ICEYE order: a mock adapter with ICEYE's published tiers and times; nothing is ordered |
| The register entries (1,221) from four open registers | The Kinéis alert when the box is isolated |
| The before and after images (Sentinel-2, Sentinel-1, MML's aerial photo) | Prices, capacities and the price of a miss (`data/cost_params.json`, estimates; the control room shows no prices) |
| Each span's next free pass from ESA's plans | The drone, shown as a concept that does not fly |
| The tamper-evident log and its verification | The operator's own work list as an explainer (built and tested, not loaded for these lines) |

Every simulated row carries `simulated = true` and the control room marks it where it is shown.

## What was measured

Each number from the weekend's code on the demo lines, with how it was measured.

| What | Number | How |
|---|---|---|
| The funnel | 167 spans, 29 with a change, 20 explained, 3 no longer raised by later passes, 6 for a person | The engine's run of 28.11.2026 (version #61), the latest event per span, as the morning list counts them |
| The explanation rate | Open data explains 72% of the changes (23 of 32) and 96% of the changed area (of 21.4 ha) | `GET /stats/explained`: real events whose check could run; the same without the grid company's own project, as no such declaration lies on these lines |
| The registers checked | 1,221 entries: 755 building permits, 359 field parcels, 96 forest-use declarations, 11 soil-extraction permits | `GET /explainers`, every entry near the lines in the database |
| A known site raised again | S-NR-041: 550 m² more persistent metal than its accepted state from 1 September, held on 38 passes | The site watch: a pixel is metal when bright on 3 of its latest 4 passes; a site is raised when at least 300 m² more holds on 2 orbits |
| The revisit of the whole grid | 10,767 km of Fingrid's lines as OpenStreetMap tags them; a free Sentinel-1 look every 24 h at the median, within 109 h on 95% of it, 157 h at the worst | `gg-coverage` on 28.11.2026 07:50 UTC over ESA's published plans for the next 19.5 days, in 1 km pieces |
| Super-resolution | SEN2SR and LDSR-S2 came no closer to the ground than bicubic interpolation, and invented edges on lake shores | Tested against MML's 0.5 m aerial photo in the exploration before the event (outside this repository) |
| False alarms | Of the 9 findings that reached a person, 4 are real sites (a scrapyard, a sand and storage yard, a gravel pit, a farm yard) and 5 false alarms: 11.9 per 100 km in the 7 months measured. Later passes dropped 3 of the 5 by themselves, so 2 (4.7 per 100 km) waited for a person; of the 6 in the queue now, 4 are real | Petri Korhonen judged each finding on MML's aerial photo around its change (`data/labels/findings_2026-11-28.json`); the window is 1 May to 26 November 2026, the observations behind the run's events, on 42.2 km of line; `python -m ggengine.measure`. Not converted to a year: the winter is not measured |
| Detection share | 7 of 12 fellings beside the line (58%, Wilson 95% interval 32% to 81%). The 5 missed are small: 4 of them had under 0.4 ha in the strip the engine watches. None of the felled declarations lay inside the right-of-way itself, so the sample says nothing of fellings there | Petri Korhonen judged the 75 forest-use declarations in the zones the engine watches on Sentinel-2 summer medians 2025 and 2026 (12 felled, 57 not, 6 unsure and left out; `data/labels/harvests_2026-11-28.json`); detected means an event the declaration explains or whose change overlaps it; `python -m ggengine.measure` |

## Data and attribution

- Contains modified Copernicus Sentinel data 2026.
- © Maanmittauslaitos (National Land Survey of Finland), CC BY 4.0.
- © OpenStreetMap contributors, ODbL: identifies the demo line and its voltage (the tower positions are
  MML's).
- Sentinel-1 acquisition plans published by ESA for the Copernicus programme: each span's next free pass and
  the whole grid's coverage. The Copernicus Data Space Ecosystem's open catalogue: every past pass and its
  relative orbit.
- Weather data by Open-Meteo.com (CC BY 4.0), from ERA5-Land (Copernicus Climate Change Service): the ground
  state (frozen, wet snow, thawed) of each radar pass.
- © OpenStreetMap contributors, ODbL: Fingrid's lines as OpenStreetMap tags them, for the whole grid's coverage and the
  autodemo's closing map (`web/data/grid.geojson`, simplified, under the same licence).
- Finnish Forest Centre (Suomen metsäkeskus), forest-use declarations, CC BY 4.0: the open register that explains
  felling near the line.
- Finnish Food Authority (Ruokavirasto), agricultural parcels, CC BY 4.0: farming explains a change on its field.
- Finnish Environment Institute (SYKE), soil extraction permits, CC BY 4.0, and building permits from the Ryhti
  register (the service names no licence; attributed to SYKE): a permitted pit or building site explains work
  beside the line, never what stands in the right-of-way.
- *Further sources are added as the engine uses them.*

## AI tools used

- Claude Code (Anthropic; Claude Opus 5.5, and Claude Fable 5.2 on Petri's side from late Friday
  evening 27.11.) writes code and documents with both coders (Petri's side from commit 1, Janne's from
  the Docker Compose skeleton on); every commit made with it carries a `Co-Authored-By` line. No
  language model is in GridGuard's decision path.
- The code channel under `.claude/`: a small client the team wrote during the event (Friday evening
  27.11.) that carries short status lines between the two coders' Claude Code sessions through the
  team's own workspace service, so neither session edits what the other is working on. It is a tool of
  the build, not a part of GridGuard; its address and keys are on each machine, not in the repository.

## Team

Petri Korhonen (data and engine), Janne Piiroinen (service and UI), Timo Oiva and Sami Malmi (pitch,
video and presentation).

## Licence

All rights reserved: you may read the code and run it to evaluate it, but not use it, copy it or build on it
without the team's written permission. See [`LICENSE`](LICENSE). Third-party data and libraries keep their own
licences, as listed under "Data and attribution" above.
