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

*To be written at the event.*

## What GridGuard does

*To be written at the event:* the morning list, the three states (explained, unexplained, unchecked),
the two queues, the cost per visit, and the three readiness levels that turn the same list from a
peacetime inspection screen into the grid's protection.

## How space data is used

*To be written at the event:* Sentinel-1 GRD from the Copernicus Data Space Ecosystem, Galileo for
the field confirmation's position, Kinéis satellite IoT for the alert when networks are cut, and
ICEYE as paid imagery priced only for what stays unexplained.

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
which walks the funnel by itself in about 90 seconds; a click hands the control room over, and Play starts the tour
again. Decisions a visitor makes are kept for the hour: the server restores the demo database every hour. The same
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

*To be written at the event.* Every simulated layer is marked in the product as well.

## What was measured

*To be written at the event,* with how each number was measured.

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

*To be decided by the team.*
