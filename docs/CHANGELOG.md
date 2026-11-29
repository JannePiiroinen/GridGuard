# GridGuard CHANGELOG

What was done and what was measured. Newest day first; under each day `### Petri` and `### Janne`,
and each session writes only under its own.

## 29.11.2026 (Sunday, the event)

### Petri

- About 13:10, the project submitted on TAIKAI (Petri saved the project page; the deadline was 14:00 locally and
  16:00 on TAIKAI): the teaser, the live demo and the repository as links, the calmer video (#82) and a new
  description replacing the pre-event one, whose Galileo, Kinéis and ICEYE lines read as built when they are
  roadmap, simulated or mocked. Recorded exactly as submitted in `docs/submission/texts.md`; the commit that adds
  it is tagged `submission`. The pitch deck was submitted separately by Sami.
- About 13:15, the licence before the repository opens (decision T60): `LICENSE` is all rights reserved; anyone may
  read the code and run it to evaluate it, nothing more without the team's written permission; third-party data
  keep their own licences. The README's "Licence" points to it. Before opening, the history was checked:
  `gitleaks git` found no leaks in 155 commits, and no server address, key or Fingrid area file is tracked.
- About 10:35, the pitch video calmer (Timo: v74 was too fast to speak over): the short tour (`?tour=short`) drops
  three details the speaker says instead (the funnel's rows on the map, the list of free sources on the span, the
  experimental super-resolution view) and gives the other ten steps more time: about 11 s a step instead of about 10,
  the register walk 2.4 s a register instead of 1.9, the before and after sweep at the long tour's pace. The long
  tour, which the hosted demo plays first, is unchanged. Recorded: 118.6 s at 1920 x 1080; the steps start at 0:02
  (the line), 0:12 (the registers), 0:28 (explained away), 0:39 (look closer), 0:57 (why no register), 1:07 (a person
  decides), 1:19 (a known site, quiet until something moves), 1:32 (the log), 1:39 (the whole grid), 1:50 (the card).

## 28.11.2026 (Saturday, the event)

### Petri

- The code channel's pull request merged at about 00:05 as a night exception decided by Petri (decision T39): it
  changes shared files and Janne was asleep; his OK is asked after the fact, and the change is reverted if he
  objects. The uncommitted local copies of its files were replaced by the tracked ones.
- P-4 and P-7, the first part, after midnight: `gg-explainers` and the explainers in `gg-events`
  (`engine/src/ggengine/explainers.py`). The forest-use declarations come from the Finnish Forest Centre's open WFS,
  paged in a fixed order and cached for the day; a declaration is valid three years from its arrival; its purpose
  and practice codes are kept as the register gives them. The operator's own work list is simulated and marked so:
  one row per span of a stated section (`data/simulated_worklist.json`, S-038 to S-130, May to October 2026), the
  right-of-way of the parallel 110 kV line inside the span's corridor. A change is explained only when the claim
  fits: at least 80% of the changed area inside explainers with a 10 m tolerance, and the explainer valid while
  the change could happen. A change that reaches beyond what was declared stays unexplained as
  `wider_than_declared`; a declaration that arrived after the change was seen is `before_declaration`; one that had
  run out is no claim at all. The rejected claim stays on the event. An explained event keeps its probability and
  score, is in no queue and asks for no action; an explanation that arrives or is withdrawn later updates the
  event in place.
  Measured on the demo line: 7,052 declarations in the line's box, 1,986 valid at the window or later, 236 within
  150 m of the line, 122 touching a corridor, 19 of them with purpose code 5; 93 simulated work list rows
  (155 ha); 14 seconds. Of the 24.3 ha changed in the corridors on 73 spans:
  - open data (the declarations alone) explains 24.3% of the area and 11 of the 73 spans;
  - without the declarations of purpose code 5 it explains 8.3% of the area and none of the spans in full. Purpose
    code 5 is land-use change ("Maankäytönmuodon muutos") in the Forest Centre's own code list 1013, read on 28.11.
    from its file dated 10.2.2022, which settles the "code list not verified" of decision T32; all 19 such
    declarations near the line also carry practice code 9, special felling leading to land-use change. That they
    are the grid company's own project is still the team's reading until Fingrid confirms it;
  - with the simulated work list 92.1% of the area and 68 spans, a figure that follows from how the list was
    drawn and is never said as measured (decision T32).
  The exploration's figure for open data inside the right-of-way was 27% with its own definitions. Three claims
  were rejected as wider than declared (one real declaration on S-010, two simulated rows). Unexplained residuals
  per 100 km a month, an upper bound for false alarms because nobody has yet looked which are real: 11.8 with open
  data only, 0.95 with the simulated work list. The local database now holds 68 explained events (56 named to a
  simulated row, 12 to a declaration of purpose code 5), 5 unexplained in the maintenance queue and 1 unchecked;
  the two-source alarms S-111 and S-056 are among the explained, so the hybrid queue has no real event. A rerun
  wrote nothing; `ledger_verify()` checked 313 links, none bad. Seen in the control room: the rejected declaration
  on S-010 with its reason, and the walk and the span's own visit price. Not done: the third check (another kind
  than declared) and the other registers. 15 new unit tests, 82 in all.

- P-7 done, about 00:35: the third consistency check, a change of another kind than declared. `gg-layers s2` now
  also writes, per span, the changed pixels that ended as bare ground (vegetation index under 0.25 in the summer
  after; a second observation row with its own source). Where at least half of what an explainer covers is bare
  ground, its claim is rejected as `different_kind`: a felling or a clearing leaves slash and ground vegetation,
  bare soil or earthworks is something else. A declaration of land-use change is the exception, because bare
  ground is what it declares. Measured on the demo line first: the changed corridor pixels have a median
  vegetation index of 0.55 the summer after, and 0.88 of the 24.3 ha changed (3.6%) ended as bare ground, on 12
  spans; the largest share on one span is 40%, so on this line the check rejects no claim and the events stay as
  they were (68 explained, 5 unexplained, 1 unchecked; the explanation rates unchanged). Beside the corridor bare
  ground is more common (about 12% of the changed pixels), so the check matters when the rate is measured there
  (P-4). A rerun wrote nothing; `ledger_verify()` checked 319 links, none bad. 5 new unit tests, 87 in all.

- Five explorations on false alarms started at about 00:50 as separate sessions (Claude Opus 5.5 asked for), because
  the thread had built the chain but not yet attacked the number that matters: 62 unexplained spans a year on 44 km
  with open data only, about 140 per 100 km a year, where Petri's yardstick is that 150 things to check on 1,500 km
  is already too many. Each session is read-only towards the repository and the database (a connection that refuses
  writes), posts nowhere, and leaves a report with numbers and test cases under `data/raw/explore/night2/` (ignored
  by git): (1) each pixel's own history as the Sentinel-2 normal and the rule's alarm rate in ordinary years,
  (2) the kind of change, so that routine clearing is batched and earthworks or a new object reach a person,
  (3) cases instead of spans, and a run of clearing along the line told apart from an isolated change, (4) further
  open registers as explainers, in the corridor and beside it, (5) a label sheet for a person to say what the 73
  changes are, and a sensitivity table of the simple levers. Their code is exploration: the engine's rules are
  written from the reports in the morning, with tests.

- The five explorations had finished by the morning (checked at about 08:00): each left a report and its key
  figures under `data/raw/explore/night2/`, and neither the repository nor the database was touched (a clean tree
  at the night's last commit; 86 events, 393 real observations, 337 explainers and the ledger's head at 319, as
  before). The figures below are the explorations' own: the engine has not recomputed them, and nobody has looked
  at the places in an image or on the ground. All are on the demo line (43.9 km) for the comparison of the summers
  2025 and 2026, where open data alone leaves 62 unexplained spans, 141 per 100 km a year.
  - *Own history* (165 processing units; the summers 2019 to 2024 fetched for the same 22 tiles). The current rule
    on the six earlier summer pairs: 1 to 15 unexplained spans in the five ordinary pairs, 15 per 100 km a year on
    average, and 109 spans after the dry summer of 2023 (248 per 100 km); so 2026 is an exceptional year, not the
    rule's ordinary noise. A pixel judged against its own earlier summers (at least four of them, three spreads
    below its normal, the year's line-wide level removed) leaves 5.0 per 100 km a year in ordinary years and 43
    after the dry summer, but in 2026 still 50 spans; it keeps 10 of the 11 spans open data explains. A harder
    threshold (four spreads) leaves 1.8 and 14 per 100 km a year and 36 spans in 2026, and keeps 9 of the 11.
  - *The kind of change.* 103 changed patches on the 73 spans; 63 of them (17.0 of the 24.3 ha) are clearing inside
    the lines' opening. Sorted by the most severe kind left on a span, 52 of the 62 go to a batch list as routine
    clearing and 10 are looked at one by one (23 per 100 km a year): six with bare ground, two fellings at the
    corridor's edge and two unsorted. A radar detector for a new strong object found clearing, not structures.
  - *Cases instead of spans.* Unexplained spans at most two spans apart joined into one case: 62 spans become 11
    decisions, three runs of clearing (54 spans; 7, 6 and 11 km, all in the opening of the parallel 110 kV line) as
    one question each to the maintenance planner and 8 single cases for a person (18 per 100 km a year). Five spans
    are pulled out of the runs by guards: four whose change reaches beyond the corridor and one three times its
    run's usual size. The radar's onset months do not move along the line, so no work front can be read from them.
  - *Further open registers.* Completion declarations, building permits, soil extraction permits and peat
    production areas explain no span on this line (none within 150 m is valid in the window); field parcels explain
    3 (62 to 59). Beside the corridor the declarations alone explain 85% of the changed area and 92% with field
    parcels. 87% of the corridor's unexplained area lies in the 110 kV line's opening.
  - *A label sheet and the simple levers.* A page with the 73 image pairs for a person to label is ready; nothing is
    labelled yet. Requiring the radar's confirmation leaves 32 (it keeps 8 of the 11 spans open data explains); an
    area of at least 0.5 ha with the radar's confirmation leaves 6 (14 per 100 km a year) but gives up 8 of the 11.

  Together: no single rule goes well under 10 per 100 km a year. The kind of change and the cases bring what a
  person looks at one by one to about 20 per 100 km a year in a clearing year, and the rest is the grid companies'
  own clearing, which only the operator's work list or one question per run can settle. Which rules enter the
  engine is decision P8 (a draft); each is written from its report with tests, its figures recomputed first.

- How the residual is said from here on, after Petri's question in the morning: per year. The engine compares one
  summer with the next, so 62 spans is a year's change, and a later satellite pass does not raise the same change
  again (an event is one row per span, and a rerun updates it). The "11.8" and "0.95 per 100 km a month" recorded
  above are those yearly counts divided by twelve, not a monthly measurement: 141 and 11.4 per 100 km a year.
  Scaled to the grid's about 15,000 km, as arithmetic from one 44 km line and not as a measurement: 15 per 100 km a
  year is about 2,250 a year, 5 is about 750 (about three a working day), and 20 would be about 3,000, but that is
  a clearing year's figure and the whole grid is not cleared in the same year. Not measured: the rule's alarm rate
  when the comparison is run more often than once a year.

- About 09:30, Petri reviewed the whole funnel and found where its focus was lost: the locked core method says
  every free overpass is compared, but the build order chose Sentinel-2's summer median against the previous
  summer and the radar's monthly mosaics, with the per-overpass radar deferred "if time is left", and every
  later session (the night's five explorations and this morning's "per year" correction included) measured
  inside that yearly frame. The control room even promised that the next free pass checks a change again,
  while no engine step compared it. Decided (T40): continuous monitoring, every free overpass compared as it
  arrives; the summer pair only measures the explanation rate. Decided (T41): GridGuard is Petri's plan, a
  change is announced and Janne builds to it, nobody waits for an OK. T37, T38 (option A, `dismiss`), P6 and P7
  (edited to T40) and P8 decided; no draft is open. The funnel is now at the top of `CLAUDE.md`, and every
  session checks its tasks against it. The backlog is reordered: the per-overpass radar (P-2), the whole grid's
  coverage (P-13), Sentinel-2 per clear scene (P-14), the control room's image views (P-15), then cases (P-12);
  P-11 (earlier summer pairs as the baseline) is dropped, replaced by P-14.
  Measured from ESA's published Sentinel-1C and 1D plan (28.11. 07:00 to 18.12. 19:17 UTC, 2,161 IW
  acquisitions, the engine's own plan reader): every span of the demo line is covered 8 or 9 times in 20.5
  days, the gap between free passes is 24 h median, 46 h mean and 109 h at worst; seven satellite and relative
  orbit pairs cover the line. Twelve places from Helsinki to Utsjoki get 8 to 23 passes in the same window,
  the worst gap 37 to 120 h, more often in the north. The processing cost for the whole grid, as arithmetic
  from the demo line's measured 106 PU a year for two orbits: about 36,000 PU a year for two orbits and about
  90,000 for all five, against the free tier's 120,000 a year; the grid's corridors with their reference
  strips are about 3,500 km2 (the demo line's 10.4 km2 for 44 km, scaled).

- P-13 done (`gg-coverage`, `engine/src/ggengine/coverage.py`, written in a parallel session and reviewed): how
  often a free Sentinel-1 pass covers Fingrid's whole grid, from ESA's published plans (S1C to 18.12., S1D to
  17.12.; the window 28.11. 07:00 to 17.12. 19:50 UTC, 19.5 days, so both satellites are planned throughout).
  The grid as OpenStreetMap tags it: 609 ways with Fingrid as the operator, 10,767 km (110 kV 4,881, 220 kV 1,027,
  400 kV 4,859; Fingrid reports about 14,000-15,000 km, so this is OSM's tagging, not its register), cut into
  1 km pieces with a 31 m corridor. Every km is covered; per piece 11 passes median (7 to 24) from 5 relative
  orbits median (4 to 8). Gap between free passes, weighted by km: 23.9 h median, 39.2 h mean, 109 h at the 95th
  percentile, 156.7 h at worst (the south-east coast, about 60.4 N 26.3 E). The worst gap of 95.0% of the km is at
  most 120 h, of 39.1% at most 72 h. The demo line from the same command: 8 or 9 passes, 23.9 h median, 46.6 h
  mean, 109 h worst. Processing cost, arithmetic from the demo line's measured 106 PU a year for two orbits: about
  64,600 PU a year for the grid's km and five orbits, 54% of the free 10,000 PU a month. 13 tests.
- P-2 done: **the Sentinel-1 layer per overpass** (`gg-layers s1-pass-fetch`, `gg-layers s1-pass`,
  `engine/src/ggengine/overpass.py`, `overpass_fetch.py`). Every IW pass over the line from 1.9.2022 to the
  newest (26.11.2026) from the free CDSE catalogue: 834 passes on five relative orbits (51, 58, 87, 153, 160),
  800 kept (34 dropped where two orbits of one direction pass on the same UTC day); 550 Process API requests
  (22 tiles, each orbit and year in one request), 17,579 tile samples at 10 m, about 1,300 PU; the ground state of
  each pass from ERA5-Land through Open-Meteo. The rule, written from the night 26.-27.11. exploration's knowledge
  and measured today: 3 x 3 speckle filter; per pass the median of like-for-like ground over the whole line
  subtracted (the right-of-way with the right-of-way, the strip beside it with the strip); **each pixel against
  itself a year earlier** on the same orbit and in the same ground state; per span part the mean, standardised
  by its own baseline; prewhitened with the measured lag-1 correlation (0.1 to 0.4); a two-sided CUSUM per orbit
  and polarisation (drift 1.0, threshold 10); a span part in alarm while at least two orbits are. Evaluated
  1.9.2025 to 26.11.2026 (1.23 years) against Sentinel-2 summer change in 2024-25 and 2025-26:
  - beside the corridor (the strip 31 to 150 m out): it raised 9 of the 39 strips where Sentinel-2 saw change and
    1 of the 64 where it saw none in either pair: 1.8 per 100 km a year;
  - in the corridor: 16 of 73 with change, 4 of 54 without: 7.4 per 100 km a year. The radar sees the
    right-of-way's own clearing weakly, as the exploration found; Sentinel-2 stays the main measure there.
  What failed first, measured: a fixed three-year normal per pixel put nearly every span in alarm within two
  months of the evaluated period (the right-of-way grows, and clearing older than the period counts as new); a
  normal per calendar month did the same; a drift of 0.5 raised as many quiet spans as changed ones. The
  comparison with a year earlier and the larger drift fixed it. The whole grid of choices is in the command's
  output. These are rates against Sentinel-2's labels, which miss what changed after the summer, so a "quiet" span
  the radar raised may be real.
  **The radar now raises alone** (decision P7 as edited): a span with no Sentinel-2 change whose part is in alarm
  gets an event in the maintenance queue with the part's measured rate as its p (0.0127 beside, 0.0602 in the
  corridor), and a declaration explains it only when valid when the radar saw the change and covering at least
  0.1 ha of the part (`explain_strip`). **Every event carries the per-pass fields** (contract change 005): the
  newest free pass that compared the span, when the current alarm began and how many passes agree. Written to
  the local database: 131 spans watched, the newest pass 25.11.2026 15:56 UTC; 70 explained, 7 unexplained, 1
  unchecked; the radar raised 4 alone (2 explained by declarations; S-061 since 19.11. and S-084 since 7.11.
  unexplained, both after the summer, where Sentinel-2 cannot see); it agrees now with 17 events, among them the
  unexplained S-010 (since 3.8.2026, 94 passes). `ledger_verify()` checked 397 links, none bad. 110 tests.
  Not done: the per-pass history rows for a chart (each pass's evidence per span), and the radar's pixels inside
  a span part (the alarm names the part, not the pixels).

- P-14 done: **Sentinel-2 per clear scene** (`gg-layers s2-scene-fetch`, `gg-layers s2-scene`, `engine/src/ggengine/scenes.py`).
  Every Sentinel-2 L2A day of each snow-free season (1 May to 31 October) over the line from the free CDSE
  catalogue, clouded at most 80%: 600 days in 2019-2026 (68 to 86 a season), clear-ground NDMI at 20 m per day
  (scene classes 4 and 5 only), 176 requests, about 120 PU. The rule: each clear observation against the same
  pixel's median in the same half month (and its neighbours) of at least four EARLIER summers; per day the median
  deviation of like-for-like ground over the whole line subtracted; z by the pixel's spread in the other summers;
  a pixel changed when it falls at least 4 spreads and 0.12 below its normal and the drop lasts (at least two later
  clear observations, their median low, 60% of all from the first low one on low); a span part in alarm with a
  patch of at least 0.12 ha. Measured per summer on the demo line (corridor spans raised / strips beside raised):
  2023 0 / 6, 2024 0 / 5, 2025 0 / 16, 2026 55 / 32. So in the ordinary summers, the dry 2023 included (where the
  summer-pair rule raised 109 spans), no corridor span is raised at all; 2026 is the clearing year. What failed
  first, measured: two consecutive low observations without the lasting test raised 90 to 105 of the 131 strips
  every summer (cloud shadow and haze the scene classifier calls clear). In 2026 the per-scene alarm and the
  summer pair agree on 49 spans; 6 only per scene (among them S-061, which the radar raised alone in November), 24
  only by the summer pair (changes that do not last through the season). With open data only, 10 of the 55
  lasting changes are explained: 45 unexplained in a clearing year on 44 km, the grid companies' own clearing in
  the 110 kV opening that the operator's work list or one question per run settles.
  The events now take their alarm from it (the summer pair stays the measure of the explanation rate, unchanged
  above): a declaration is judged at the day the change was first seen; every event says since which clear scene.
  An unexplained event raised by the summer pair whose span the per-scene layer checked and found no lasting
  change in is taken out of every queue (kept, never deleted, the change in the ledger): S-029, S-037, S-131. Local
  database: 4 unexplained in the maintenance queue (S-027 wider than declared, S-035, S-040 another kind than
  declared, S-084 raised by the radar on 7.11.), 1 unchecked (the lake); 9.1 per 100 km a year with the simulated
  work list. A rerun writes nothing; `ledger_verify()` checked 458 links, none bad. 131 tests.

- About 14:00, decisions T46 and T47. Every screen will show the code's version and the data's: `scripts/gg-version`
  prints the checkout's version (`#54 8e97637`: the pull request that made the commit on `main`, and the commit,
  `-dirty` with uncommitted changes); Compose passes it as `GG_VERSION` to the API and the web; the engine logs every
  finished command with that version in the new table `engine_run` (`db/migrations/007_engine_run.sql`,
  `engine/src/ggengine/runlog.py`), and `GET /health` gains `version` and `engine` (the contract in
  `docs/architecture.md`). Why: on the two machines the same code showed 3, 5 and 6 findings for a person, and no
  screen said which code or data it was. The autodemo's steps are in the contract for Janne. 165 engine tests and
  the database tests pass.

- About 14:45, decisions T47 and T48: the autodemo, built in Janne's area while he was away (Petri's call).
  `web/autodemo.js` and `autodemo.css`: a Play button on the morning list walks the funnel in 10 steps on the stack's
  own data (11 when a dismissed finding has come back), about 90 seconds, read-only; the arrow keys and a clicker's
  Page Up and Page Down step back and forth, Space pauses, Esc or any click hands over; the event's page opens in a
  frame above the map, so nothing reloads. The version label (T46) under the GridGuard name on every page
  (`web/version.js`, `GET /health` `version` and `engine`), and the morning list's unexplained count split into
  "in a queue" and "no longer raised". The engine now gives the right-of-way findings their next free look in hours
  (`events.free_look`; it was empty for them): on Fingrid's lines all six findings say 64 h. Checked in the browser
  on Petri's stack (Fingrid lines): every step's view and caption, stepping back and forth, pause. 166 engine tests,
  47 API tests and the database tests pass. Petri's stack needed 006 and 007 applied in place.

- About 14:45, decisions T49 to T52. Kinéis is simulated by the API (Janne), the isolated mode is shown in the
  hands-on demo, Galileo OSNMA moves to the roadmap, and the engine will list the Copernicus very high resolution
  archive images taken after a finding's change began. Measured in the Copernicus catalogue over Fingrid's two lines:
  no ICEYE image; 200 Contributing Missions products, among them WorldView-2 of 22.6.2026 (0% cloud), Pléiades
  2024-2025 and Pléiades Neo 2024-2025. Sami's funnel for the pitch was measured on the demo's own data (66.2 M pixel
  comparisons, about 67,000 naive alarms, 3,550, 356, 57, then 29 spans, 9 unexplained, 6 for a person) and is in
  Atlas as images and a page.

- About 15:15, the autodemo for the video (Petri's notes on the first run): the image step is now calm, about 24 s:
  zoom in on the finding, a slow sweep of the before and after line across it (on S-HN-068 the scrapyard's metal
  reaches closer to the line in summer 2026 than in 2025), the other kinds briefly, MML's aerial photo zoomed in,
  back to the satellite image; the options step is shorter (6.5 s) and, after Janne's PR 58, says no prices.
  `scripts/record-autodemo.mjs` records a run as an MP4: the first test came out at 1920 x 1080, 30 fps, 103 s.

- About 15:30, decisions T53 to T55: the hosted live demo. `deploy/docker-compose.hosted.yml` runs the same database,
  API and web behind one nginx origin (control room at /, API at /api/) on a local port for Petri's Cloudflare tunnel;
  the bare address opens the autodemo with a welcome line, and Play pulses once the visitor takes over.
  `deploy/hosted.sh` dumps the demo database (16.6 MB with its images and ledger), pushes code and dump to the server
  over ssh (the alias from the person's own environment, never in git), loads the dump on first start and restores
  it every hour from cron. The database password is made on the server and never leaves it.

- About 15:45, the hosted demo went live at https://gridguard.sunrisesoftware.app (decisions T53 to T55). Docker from
  Ubuntu's packages on Petri's server (installed without restarting anything; every other service on it still ran
  after), the stack in /opt/gridguard on 127.0.0.1:8390 (about 120 MB of memory), a published route on the server's
  Cloudflare tunnel, and the hourly reset in cron. Checked through Cloudflare: the redirect to the autodemo, config.js
  with the /api address, health on #62, the same six findings, the ledger's head. The autodemo video went to Atlas as
  GridGuard-autodemo-v61.mp4; its first upload downloaded without an extension and would not open (LESSONS). The venue's
  DNS kept a "not found" for the new name for up to 30 minutes because it had been looked up before the route existed
  (LESSONS). Handoff to the next session in Atlas (CASSINI-2026-MSG-KETJUNVAIHTO-PETRI-LA).

- About 16:30, the autodemo shows its sources (Petri watched it: the open registers were skipped over, and the image
  step read as an empty field). `GET /explainers` (`bbox`, `kind`) returns every register entry the engine checks
  a change against as GeoJSON, each geometry simplified to 2 m for the map only (1,221 entries on the demo lines:
  755 building permits, 359 field parcels, 96 forest-use declarations, 11 soil-extraction permits; about 500 kB).
  The autodemo now has 12 steps, about two minutes: a new step draws every register on the map and lights each in
  turn with its count and publisher, zoomed to where most kinds of register meet the line; the explained example
  draws the declaration and the change inside it with the declaration's id and validity; the finding's image step
  opens on MML's aerial photo framed 110 m on either side of the change, so the site beside and under the line is in view on
  any screen, before the Sentinel-2 sweep; a new step shows every free measurement on the span (on S-HN-068: 9, 1
  raised it, 1 more sees a change, 7 see none); and "why no register explains it" names every register with what of
  it touches the span. Checked on the local stack (#65 plus this branch): all 12 steps and their captions.

- About 17:30, the decision, the threshold and the ending in the autodemo (Petri's decisions T56 to T59, after he
  watched the video). Found first: the scrapyard S-HN-068 is in the queue because no person has accepted it (the
  summer radar sees 27.75 bright pixels of metal in the right-of-way; its site watch sees no growth since the
  summer), so the video never says it crossed a threshold. The real known site that did is S-NR-041: 550 m2 more
  metal than its accepted state from 1 Sep, held on 38 passes.
  - "No action: known site" (`accept`, migration 008): what is there becomes the site's accepted state, the finding
    leaves the queue, it is not a false alarm, and it comes back when the change begins after the decision (the
    engine's site watch already starts the accepted state at any decision). `GET /events/{id}` says the site watch's
    rule (`site_watch`: 300 m2, 2 orbits, 3 of 4 passes), mirrored from the engine.
  - The experimental super-resolution view (`superres_sim`, `python -m ggengine.superres`): the clearest Sentinel-2
    scene interpolated to 2.5 m, always simulated, said with T28's measured result (SEN2SR and LDSR-S2 no closer to
    the ground than interpolation, invented edges). Written for 7 events.
  - Fingrid's whole grid for the closing (`python -m ggengine.gridweb`): 995 OSM ways simplified to 6,764 points
    (212 kB, `web/data/grid.geojson`) and the revisit from gg-coverage's result of 28.11. 07:50 UTC
    (`web/data/coverage.json`: 10,767 km, gaps 23.9 h median and 109 h at the 95th percentile).
  - The autodemo, 15 steps, under three minutes: the experimental view in the image step; "A person decides" ends on
    "No action: known site"; "Quiet until something moves" opens S-NR-041 on its aerial photo with the new metal and
    says the threshold from the service; after the log the map rises to the whole grid, then a closing card with the
    funnel in one line and the stack's own counts (42 km, 1,221 register entries, 29 spans with a change, 6 for a
    person).
  Checked: API tests 56 passed, engine tests for the two new modules passed, db tests passed with 008; a headless
  recording of the whole run (166 s) before the last fix of the image step's list.

- About 17:20, the short tour for the pitch's video (`?tour=short`): the pitch is three minutes with a one-minute
  intro, so the video must stay under two minutes, while the hosted demo keeps the long tour (164 s). Every step
  keeps its place and its data; the timings shorten, and the queue card, the finding's title, the cycle through
  the other image kinds and the way back to the aerial photo are left out of the short one.
- About 17:35, the jerk at 0:54 of the pitch video: leaving the image step clicked the image back to true colour (a
  new map, blank while loading), and the caption bar flipped to the top and back while the frame smooth-scrolled to
  the measurements, because it takes the edge the target leaves free. Now no step resets the view when it is left,
  and a frame step spots its target at once with the bar held for the scroll. The short tour shows MML's aerial photo
  again for 3.6 s after the experimental view. Recorded: 118 s, the transition smooth.
- About 18:00, the official baseline (Petri): `git tag baseline-2026-11-28` on #77 f2178e5, the code the hosted demo
  runs, with the pitch video GridGuard-pitch-video-short-v74.mp4 (118 s) in Atlas. Announced in the thread, the
  code channel and Atlas's status. Everything after it is polish; the video can be recorded again in minutes.
- About 19:00, the pitch's two missing numbers (P-20), each judged by Petri and computed by `python -m ggengine.measure`
  from the database and the labels in `data/labels/`:
  - False alarms: the 9 unexplained findings of the run of 28.11. (version #61), judged on MML's aerial photo around
    each change: 4 real sites (S-HN-068 scrapyard, S-NR-041 sand and storage yard, S-HN-103 gravel pit, S-HN-012 farm
    yard), 5 false alarms (S-NR-045 forest right-of-way, S-HN-074 felling beside the right-of-way, and three fields
    the site watch no longer raises). Window 1 May to 26 November 2026 (the observations behind the events), 42.2 km:
    11.9 false alarms per 100 km in those 7 months, 4.7 still in the queue; not converted to a year.
  - Detection share: the 75 forest-use declarations valid between the summers in the zones the engine watches, judged
    in a small labelling page (one pair at a time, keys 1 to 4, each answer saved at once) on Sentinel-2 summer medians
    2025 and 2026 (148 requests, 70 processing units): 12 felled, 57 not, 6 unsure. The engine raised 7 of the 12
    (58%, Wilson 95% interval 32% to 81%), all through the strip beside the corridor (`per-scene-beside`); the 5 missed
    have 0.05 to 1.0 ha in that strip, 4 of them under 0.4 ha. None of the 12 lies inside a corridor (one touches it
    with 0.01 ha), so the sample measures fellings beside the line, not in the right-of-way.

### Janne

- Phone, Janne's third test: the span's card on the map opens the reasoning from anywhere on it, not only its link;
  the before and after comparison on a phone takes one finger as the comparison line (and an upright swipe scrolls
  the page) and two fingers to move and zoom the image (MapLibre's cooperative gestures, with our own help text);
  before, one finger moved the image and the line could not be dragged. Checked with touch at 390 x 844: one finger
  moved the line from 50% to 10% with the image still, two fingers moved the image, a tap on the card's text opened
  the reasoning.
- Phone map, from Janne's second test: a tap on the map found no span (the line is a few pixels wide); a tap now looks
  within 16 px and prefers the span with a finding, and on a phone it shows the span's card with "Open the reasoning"
  instead of leaving the page (a desktop click still opens the reasoning). A queue card on a phone scrolls the map
  onto the screen and frames the span above the legend; the span's card is drawn above the legend (it was under it,
  so its link could not be tapped) and the legend is smaller on a phone. Checked in headless Chrome with touch at
  390 x 844: a tap 10 px beside S-HN-068 opens its card; from the queue the card is on screen and its link tappable.
- Phone fixes from Janne's test of the hosted demo: the map takes two fingers on a phone (MapLibre's cooperative
  gestures), so one finger scrolls the page past it, and it is 55% of the screen instead of 70%; the event's image
  kinds are a two-column grid of rectangles inside their box (three of them overflowed it); the autodemo scrolls each
  step's target onto the screen (on a phone the map sat below the lists, so the map steps showed the queue) and moves
  its caption bar to whichever edge leaves the target free (on a desktop the full-screen map keeps the bar at the
  bottom as before). Measured in headless Chrome at 390 x 844: the bar overlaps its target on 1 step of 13 (the
  sources list, taller than the screen), all 8 image buttons inside the box; at 1440 x 900 the map steps are as before.
- The crisis moment, rehearsed for real on Janne's machine (decision T31, backlog J-2 done): Wi-Fi off, the header
  turned Isolated, the API wrote one simulated Kinéis row (`016b0ad779...`), the ledger verified 60 of 60, and with
  Wi-Fi back the mode returned to online with no second row. Earlier the same day, with every outside name blocked in
  headless Chrome: the morning list, the log verify, an event's reasoning with images and the phone (reloaded fully
  offline) all worked; only the basemap's style failed, and the map fell back to its offline style.
- The Kinéis alert, simulated (decision T49): when the API's probe turns isolated it writes one 16-byte
  `outbound` row (11 bytes of alert fields, the first 5 bytes of the ledger head; layout in
  `docs/architecture.md`), `simulated` true, chained by the ledger's trigger; a background check every 15 s means
  no screen has to be open. Tested on a copy of the demo database with an unreachable probe: one row in 28 s,
  payload `016b0ad6ce00000b000139bee3b86cbf`, the chain verified 60 of 60, the health's alert read
  `kineis` / `sent` / simulated. 50 API tests pass (payload layout, clamping, one alert per turn to isolated).
- The morning list's header is one row again from 1280 px up (it wrapped into two after the Play button came):
  the line's summary gives way first with an ellipsis, the gaps are tighter, "Waiting for the field" reads
  "Field tasks" and the log head shows 8 hex. Measured in headless Chrome: 66 px high at 1280, 1440 and 1920 px
  (was 106-112 px at 1280 and 1440).
- The cost calculator is hidden (Janne's call, 28.11.): its worst-case figure for the whole grid would be the
  first number a Fingrid reader sees, and its inputs are estimates. The morning list no longer links it and the
  web image no longer serves `cost.html`; the page and `GET /cost` stay in the repository to bring back once
  measured shares exist.
- No prices in the control room's options (Janne's call, 28.11.): ICEYE's, a crew's and a drone's real prices
  are not known, so the reasoning page, the morning list's cards and the autodemo show what each option does
  and how soon it answers, not a euro figure. Waiting for the free look still says "free". The cost
  calculator keeps its inputs, all marked as estimates.
- A dismissed finding comes back (Petri's rule of 28.11.): when the engine sees the change begin again after
  a person said "nothing there" (`first_seen_at` later than the dismissal), the event returns to its queue
  marked "Changed since you dismissed it" on the card and in the reasoning; the funnel no longer counts it as
  dismissed. The reasoning names #59's site watch ("More metal in the right-of-way"). Checked on a copy of
  the database: S-HN-012 dismissed left the maintenance queue and came back marked once its change began
  again. Janne's stack ran row-state, row-watch, events, images and views: 6 for a person on Fingrid's lines.
  43 API unit tests.
- The cost calculator follows the whole funnel (after Fingrid's remark of 27.11. that 10 EUR per km is good
  and 100 EUR clearly too much): of the findings left for a person, the shares settled at the desk and by the
  next free pass cost nothing, the share checked on a planned route costs the level's piggyback visit (150
  EUR), only the rest takes the paid path. The shares default to 0 (the worst case, shown beside the result);
  a button fills an example marked as not measured (50% desk, 20% free pass, 20% route: 17 EUR per km a year
  against 117 in the worst case). Shares adding up over 100% are refused. 42 API unit tests.
- The cost calculator (J-4): `GET /cost` gives the cost per km and year of what reaches a person: findings
  per 100 km a year (default 18, decision P8) times the cost of settling one by the imagery rule (an image
  first when it costs less than q times a visit, then a crew for the rest; otherwise a crew), with prices
  from the level's `cost_params`; the free screen costs nothing. `cost.html` (linked from the morning
  list) lets a person change every input. At normal conditions: 117 EUR per km a year, 4,935 EUR for the
  42 km of Fingrid's two lines, about 1.76 million EUR for 15,000 km; with a 300 EUR image, 89 EUR per km.
  Every input is an estimate and marked so. Checked in headless Chrome; 41 API unit tests.
- `ICEYE_MOCK_SPEEDUP` reaches the API through Compose (600 on Janne's stack: a check image goes from order
  to delivery in about 3 minutes for a judge trying it). Janne's stack on Fingrid's lines with the MML key
  and the engine's truststore: 5 for a person (S-HN-012, -068, -074, -103, S-NR-041), each with six image
  kinds including MML's orthophoto, as on Petri's.
- The readiness level (J-3): `POST /readiness` (who and why required, chained); `GET /readiness` gives each
  level's parameters from `cost_params`; the queues take `?level=` and say for each item whether it fits
  that level's weekly capacity (the preview shows the capacity cut; the engine re-scores under a level only
  once a person sets it). The control room's readiness chip opens a dialog with the three levels; the side
  panel previews the queues at each level with the capacity line drawn.
- The ICEYE mock adapter (P-18, announced as a contract change under T41): `db/migrations/006_image_order.sql`,
  `POST` and `GET /events/{id}/image-orders`. An order writes an `order_image` action (chained) and a plan
  from ICEYE's published tiers (approval about 20 min, imaging in a window of at least 24 h from 12 h ahead,
  delivery 3 h after), accelerated 60x by default (`ICEYE_MOCK_SPEEDUP`) and simulated; the state is read
  from the plan at the time asked. Tactical Access is rejected without a subscription. The reasoning shows
  both tiers with their times, the order's timeline updating on its own, and the next free pass in hours
  everywhere (T40). `db/tests/test_image_order.sql`; 39 API unit tests.
  Checked in headless Chrome on a throwaway copy of the database (so no test rows reach the demo): the
  preview, the level set to disturbance (refused without a reason), and a check-image order on S-HN-074
  going Ordered, Accepted, Imaged, Delivered on a 600x clock. The reasoning names #48's and #49's
  sources: the state of the right-of-way and metal objects in it.
- The seeds follow any demo line (Petri's switch to Fingrid's two 110 kV lines, #44): each case is
  keyed by its place on the original 131-span line and mapped onto the loaded spans in order; the seed
  decisions find their events by what they are (the hybrid case for a visit, the one whose declaration
  was narrower), not by span id. Checked on a throwaway database with 103 + 64 spans named S-HN-001 and
  S-NR-001: all 12 cases land, the crew and the image go to the right ones, the two reports attach, the
  ledger verifies. The reasoning names the engine's sources (each clear Sentinel-2 scene, each radar
  pass, the strip beside, the monthly mosaic score) with their own units instead of calling every
  Sentinel-2 number NDMI. Janne's stack ran the whole chain on the old line with his own CDSE account:
  60 real events (55 explained, 4 unexplained in the maintenance queue, 1 unchecked), as on Petri's;
  explanation rate 17% of the changed area with open data, 0% without the operator's project, 89% with
  the simulated work list (59 events, 25.3 ha).
- `GET /stats/explained` (contract, T32): the explanation rate by changed area and by event, as all open
  data and without the grid company's own project (Metsäkeskus purpose code 5, from
  `explainer.version`), with the simulated work list reported apart and marked; counted over the real
  events whose check could run, seed rows left out, with the sample and how it was measured.
- Petri's two fixes from the code channel: the image route takes the four new kinds (`change`,
  `false_colour`, `scene_true_colour`, `orthophoto`; an unknown kind is still a 422), and a kind with one
  image only (the change itself) is shown alone, without the line to drag. J-5 dropped (T42: the stage
  shows the field view in a browser). 36 API unit tests.
- `GET /log/verify` (contract): `ledger_verify()` with the links checked, the first bad link (null when
  the chain holds), the head and when it was verified. The control room's bar has a Log button that
  recomputes every link on demand and turns green with the count or red with the broken link, for the
  crisis moment on stage (J-2). Checked over CDP: 17 of 17 links verified on the local stack.
- `GET /health` gives the contract's fields: `mode` (online or isolated, from whether the box can open a
  connection to `HEALTH_PROBE_HOST`, cached 20 s; not claimed without a probe), `data_age_h` and
  `last_sync` from the newest observation, `pending_reports` (field tasks sent with no report since),
  `readiness`, `ledger_head`, `alert` (the newest outbound row, else `none`). The control room's bar
  shows them: "Isolated: working without a network", waiting field tasks, the alert, the log head.
  Checked: with an unreachable probe the API says isolated and the bar shows it with every other host
  unresolvable in the browser; restored, online. 35 API unit tests.
- Continuous monitoring in the control room (T38, T40, T41; Petri's list of 28.11. morning, built to
  #32's contract): each event shows when the change was first seen, the latest free pass, how many
  passes agree and the span's next free pass; each queue card the next free pass with when its result
  is known, beside it the fastest paid check with its price. The reasoning lists every source's latest
  word on the span, so a second source (the radar) shows whether it agrees. A person may dismiss a
  finding ("nothing there"), always with a reason (refused without one by the API and the database):
  it leaves the queues, stays in the log and the funnel counts it. The drone is an option marked as a
  concept that does not fly. The comparison names the four new image kinds and shows images smoothed,
  with "Show pixels" for the 10 m grid as it is (Petri's suggestion). Checked over CDP: all views
  render, the slider moves and syncs, a dismissal without a reason is refused and with one the event
  leaves the maintenance queue. 32 API unit tests.

- P-15 done (`gg-views`, `engine/src/ggengine/views.py`, written in a parallel session and reviewed): for every
  unexplained event the control room's other views: `change` (the summer NDMI drop with the engine's changed
  pixels ringed and the corridor drawn), `false_colour` (shortwave infrared, before and after), `scene_true_colour`
  (the single clearest scene over the box itself, before and after, with a haze test: a visibly hazy day the scene
  classifier called 99% clear is no longer chosen) and `radar_vh` (the median of one orbit's passes in the 60 days
  before and from the first sighting, from the cached per-pass images, no processing units). `orthophoto` is
  skipped: no MML key on this machine. About 61 PU while built, 0 on a rerun. 15 tests.
- **The 13:00 gate passed on Petri's machine** at about 11:00: the Compose stack (built from Janne's files, the
  database's three lines added to `.env` by Petri) started in 35 s, and every engine step of the README ran into it
  from the caches in about 3.5 minutes (grid 3 s, terrain 2 s, summer pair 2 s, monthly radar 11 s, per-pass radar
  77 s, per-scene Sentinel-2 77 s, plans 3 s, explainers 2 s, events 2 s, images 28 s, views 4 s), then the seeds.
  The same events as on the development database: 55 explained, 4 unexplained, 1 unchecked, the radar raised 4
  alone; the control room shows the line, the funnel, the next free pass in hours with the faster paid check
  beside it, and the event's views. Found and handed to Janne: the API's image route accepts only `true_colour`
  and `radar_vh`, and the comparison needs a before and an after image, so the `change`, `false_colour` and
  `scene_true_colour` views do not show yet.

- **The demo moved to Fingrid's two 110 kV lines** (decision T43, PR 44): Hikia-Nurmijarvi (103 spans, 28.4 km) and
  Nurmijarvi-Ruotsinkyla, circuits I and L on one tower row (64 spans, 15.0 km), 167 spans, 42.2 km, with Fingrid's own
  right-of-way as the corridor (74.9 and 64.6 ha within the spans' slabs). Fetched for them: 846 Sentinel-1 passes
  since 1.9.2022 (783 requests, 1,061 PU), 613 Sentinel-2 season days 2019-2026 (232 requests, 132 PU), 96
  forest-use declarations and 359 field parcels within 150 m (199 parcels touching a corridor). Measured:
  - Sentinel-2 per clear scene, corridor spans with a lasting change per summer: 2023 3, 2024 5, 2025 1, 2026 0
    (beside the corridor 10, 14, 11, 18). The summer pair 2025-2026 saw change on 15 spans, all 15 explained by open
    data (100% of the area), most of it farming on the fields under the line.
  - Sentinel-1 per pass, 1.9.2025 to 26.11.2026 (1.23 years), against Sentinel-2 change in 2024-25 and 2025-26: the
    corridor raised 10 of 134 quiet spans (19.2 per 100 km a year), the strip beside it 3 of 97 (5.8); with three
    orbits required, 7.7 and 1.9. Six spans are in alarm now, raised by the radar alone in October and November 2026,
    and field parcels explain all six (autumn ploughing under the line).
  - So today on Fingrid's lines **nothing reaches a person**: 6 events, all explained; 0 unexplained.
  - **A replay of the summer of 2024** (`gg-layers s2-scene --season 2024`, `gg-events --now 2024-10-01`, in a
    separate database): 5 spans of Hikia-Nurmijarvi with a lasting change in the right-of-way first seen on 27.7.,
    11.8. and 14.8.2024 (S-HN-065, 066, 071, 072, 073; about 60.58-60.60 N, 24.89-24.90 E, 16.8 to 18.5 km from the
    Hikia end; 0.04 to 0.2 ha each), none explained by open data: 3 in the hybrid queue, 2 in the maintenance queue.
    Most likely Fingrid's own right-of-way clearing; asked from Fingrid.
  Fixed on the way: the pass catalogue, the Sentinel-2 day list and the weather were cached by date only and would
  have given a new area the old line's passes and weather; they are now cached per area. The 2022 field parcel layer
  has no `TUNNUS`; parcels are paged by their base parcel and number. 150 tests.

- **The demo on Fingrid's lines in 2026** (Petri's decision after the check of 28.11. noon). The check, with open data
  and MML's orthophoto: nothing new inside the right-of-way in 2026, no building permit or construction inside it
  in 2025-2026 (SYKE Ryhti: 13 permits from 2024 on within 150 m, none inside the right-of-way or the border zone),
  the laser heights of the Forest Centre are from 2020 and 2023 and cannot speak for 2026. But the orthophoto shows
  third-party use inside the right-of-way that change detection cannot raise because it is old: a gravel pit
  (S-HN-103), a scrap and material yard (S-HN-068), earthworks and storage (S-NR-041), a storage yard (S-HN-012).
  Built for it:
  - Building permits (Ryhti, a 75 m site around the permitted building, valid from the decision to a year after
    completion) and soil extraction permits (SYKE, a 200 m pit around the permit's point, valid between its dates)
    as explainers: 755 and 11 near the lines, 50 and 1 valid in 2025 or later.
  - The strip beside the corridor raises events (Sentinel-2 per scene), p its measured rate on these lines
    (0.07 a strip-year, 2023-2025): 18 strips with a lasting change in 2026, 17 explained (construction near
    S-HN-056/057/060 and S-HN-003 by building permits, felling by declarations, the pit beside S-HN-102/103 by a
    valid extraction permit), 1 unexplained: S-HN-074, felling wider than declared, since 8.8.2026.
  - **The state of the right-of-way** (P-17, `gg-layers row-state`, `rowstate.py`, events of layer `structure`):
    bare ground in Fingrid's opening in the newest summer, fields left out, at least 15% of the corridor's clear
    pixels and 0.12 ha; a municipal permit never explains it (it says the work is lawful, not that the operator
    agreed in its own right-of-way). Raised: S-HN-068 and S-HN-103, the two the orthophoto showed first.
  - The image option carries ICEYE's tiers (`data/cost_params.json` `image_tiers`): commercial, known 15.3 to 27.3 h
    after ordering, and Tactical Access, 3 h, not available without a subscription.
  Corrected on the way: the gravel pit at S-HN-103 has a valid soil extraction permit for 2020-2030 (173,000 m3),
  its point 8 m from the line inside the right-of-way; the morning's thread line saying its last permit ended in
  2014 was wrong (a manual query was cut at five results) and was corrected in the thread. Fingrid's lines now:
  26 events, 23 explained, 3 unexplained for a person (S-HN-074, S-HN-068, S-HN-103). Not done: the orthophoto view
  (MML's certificate chain is not trusted by the engine's Python; a decision for Petri). 155 tests.

- **Metal in the right-of-way and the orthophoto view** (on Petri's request to keep the scrap yard and the farm yard in
  the demo). A second, independent state source (`rowstate.py`, `gg-layers row-state`): in Sentinel-1's 10 m summer
  passes, per orbit, corridor pixels at least 6 dB brighter than the line's corridors (towers left out, 25 m) are
  metal: vehicles, machines, scrap, roofs. Ranked on Fingrid's lines (summer 2026, six orbits): 1. the scrap yard
  S-HN-068 (27.8 bright pixels on average), 2. the earthworks and storage S-NR-041 (24.8), 3. a 1991 outbuilding
  inside the right-of-way S-NR-062, 4. S-NR-042, 5. the farm yard S-HN-012 (10.8). Raised at 10 or more: S-HN-012,
  S-HN-068, S-NR-041; the threshold was set on these lines with the orthophoto as the reference, not validated
  elsewhere. The engine now verifies TLS against the operating system's roots (`truststore`, Petri's decision:
  MML's and SYKE's Telia root is missing from the bundle of uv's Python), and the orthophoto view comes from MML's
  WMTS tiles (`GG_MML_WMTS_URL`; MML's open WMS has no orthophoto layer). Fingrid's lines now: 28 events, 23
  explained, 5 for a person: S-HN-012 (farm yard, metal), S-HN-068 (scrap yard, metal and bare ground), S-HN-103
  (gravel pit, bare ground; a valid extraction permit shown beside it), S-NR-041 (earthworks and storage, metal),
  S-HN-074 (felling wider than declared beside the corridor); each with the true colour, the change, false colour,
  the best scene, the radar and the orthophoto. 157 tests.

- **The site watch: every pass against the accepted state** (`gg-layers row-watch`, `rowstate.py`, on Petri's
  question how GridGuard reacts when something at a known site changes). On every Sentinel-1 pass of the year, each
  orbit on its own: corridor pixels 6 dB or more above the line's corridor median of that pass, towers (25 m) and
  field parcels left out; a pixel is metal when bright on 3 of its latest 4 passes (a speckle flash is one pass, a
  container stays); the span's metal count is compared with its accepted state: the summer, or the 30 days after a
  person's latest decision on the span's right-of-way finding. Growth of 3 or more pixels (300 m2) at the newest pass
  of two orbits raises the site again, with the first pass of the growth, the newest pass and the passes that agree.
  On Fingrid's lines (six orbits, 2026): the scrap yard S-HN-068 stays at its summer count on every orbit (moving
  containers within the yard raise nothing); grown since the summer: S-HN-012 (farm yard, since 1.9., 18 passes),
  S-HN-103 (gravel pit, since 13.9., 15), S-NR-041 (earthworks and storage, since 1.9., 38, three orbits), S-NR-045
  (since 2.10., 12). Measured on the way: without the field parcels left out, ploughed fields turned bright in the
  autumn and raised 10 spans; their 3 events from that first run stay in the database out of every queue (events are
  never deleted), and every run now writes a fresh row for every span. A summer accepted state compared with the
  autumn can still carry leaf-off and wet soil; a person's decision gives a closer accepted state. Fingrid's lines
  now: 6 for a person. 159 tests.

## 27.11.2026 (before the event: the night's exploration outside the repository, then preparation; from 17:00 the event)

### Petri

- Commit 1 (the documentation prepared before the event, no code) pushed to `main` at about 18:15; the repository
  is private. The data model and API contract fixed from Janne's proposal with five refinements (decision T35),
  written into `architecture.md`; enum values are English from now on.
- `db/`: the schema as migrations (`001_schema.sql`, `002_ledger.sql`) with the tamper-evident ledger: one
  chain filled by triggers on event, field_report, readiness and outbound, append-only, verified by
  `ledger_verify()`. `db/test.sh` runs the migrations and 31 database tests in a throwaway container
  (`imresamu/postgis:17-3.6`, about 4 s): chain order, zero-hash start, time-zone-independent
  verification, refused update/delete/truncate, a tampered payload found at its link, explained events
  need an explainer and no rejected reason, idempotent field reports, OSNMA states, the 16-byte alert.
  Added to the contract: `span.criticality_simulated`, and the ledger filled by triggers instead of
  calls from the engine and the API.
- P-1 done: `engine/` (Python, uv) and `gg-grid`. OSM way 33691045 (tagged 400 kV, ref 1896) identifies the
  demo line, because the MML topographic database does not record voltage (classes measured on sheet N4134L:
  22311 high-voltage line; 22392 and 22394 its poles). Towers take the nearest MML pole within 12 m of an OSM
  tower (the parallel 110 kV line runs 27-32 m west), else the OSM position; ordered by chainage from the south,
  ids `T-001` to `T-132` and `S-001` to `S-131`. Measured on the real line: 44.16 km, 132 towers, 112 from MML
  and 20 from OSM, no plate numbers in OSM (numbers are ordinals), 131 spans (median 338 m, max 571 m); corridor
  (31 m from the 400 kV line or 25 m from the 110 kV line) 361 ha, reference strip (60-150 m) 678 ha, overlap
  at most 0.2 m2. Floating-point overlay in GEOS returned the whole corridor as its intersection with the
  reference strip on three spans; overlay on a 1 cm grid fixed it, and the engine now refuses an overlap over
  1 m2. 9 unit tests. Downloads: nine MTK 2025 sheet halves (47 MB) and one Overpass query, under `data/raw/`.
- P-2, first part: `gg-layers s2` and `gg-layers s1-fetch` (Copernicus Data Space, Process API, EPSG:32635 on a
  20 m grid, cached under `data/raw/`). Sentinel-2 summer medians 2025 and 2026 in 22 tiles of six spans, and the
  night's rule per pixel (NDMI drop at least 0.12 to at most 0.35, NDVI before at least 0.3, at least 3 clear
  observations, patches of at least 3 pixels); per span the changed area in the corridor and the residual (corridor
  minus reference strip median NDMI change), written as observations. Measured on the demo line: 130 of 131 spans
  checked (one has under half of its corridor valid), 73 with change, 24.3 ha changed in the corridor against the
  night's 25.0 ha with its own corridor definition; about 4 minutes. Sentinel-1 IW monthly mosaics, VV and VH in
  dB, for the whole line (186 x 2171 pixels): 47 months 11/2022-9/2026 complete, 10/2026 not yet published;
  126 MB, about 1.5 minutes. 17 unit tests.
- T36 after the team's talk with Fingrid's representative: the core method for the whole transmission grid
  (scan everything when free data arrives, detect against each pixel's own normal, screen with the registers
  and the operator's work list, investigate only the unexplained residual at critical sites), and the hands-on
  demo for three users: the engine, the control room view with the before and after images, the field
  engineer's phone view. Written into `product.md`, the Saturday 20:00 gate and P-9; recorded in Atlas as
  the team's decision. Corner reflectors on critical towers to the roadmap (Fingrid: installable, a one-time
  cost).
- Contract change for T36: the table `event_image` (migration 003) for an event's before and after images:
  kind (`true_colour`, `radar_vh`), role (`before`, `after`), the period, the footprint, the PNG (signature
  checked, at most 2 MB) and its SHA-256 computed by the database; deleted with the event, not in the ledger.
  6 new database tests, 36 in all, pass on `imresamu/postgis:17-3.6`.
- P-8, first part: `gg-layers s1-plans` reads ESA's published Sentinel-1 acquisition plans (KML, the page from
  `GG_S1_PLANS_PAGE`). Per satellite it takes the newest file issued by now, keeps only IW acquisitions and counts
  one for a span only when its footprint, shrunk by 2 km, covers the span's whole corridor, because the KML gives a
  long datatake as a few corners. It writes `span.next_free_pass_at` and `next_free_pass_mission`. Measured on
  27.11. at 19:25 UTC from the plans of Sentinel-1C (issued 26.11.) and 1D (issued 27.11.), 2161 IW
  acquisitions: no planned pass touches the line before Mon 30.11. 04:45 UTC (1D, relative orbit 51), which covers
  all 131 spans, so the free wait is 57.3 h for every span. 9 passes over the line until 17.12., 8 of them over
  the whole line (median gap 23.9 h, longest about 4.5 days, 2.-7.12. and 7.-12.12.). One pass (30.11. 15:55, orbit 58)
  covers the line without the margin but only 57 spans with it, as designed. 4 new unit tests, 21 in all.
- P-9 done: `gg-layers images` writes the before and after images of every unexplained event into `event_image`
  (T36): the Sentinel-2 summer median of clear observations (SCL without cloud, shadow, cirrus or saturation) in
  true colour, B04/B03/B02 stretched as sqrt(3.5 x) so dark boreal forest stays readable, 10 m pixels, the span
  and 250 m around it on the 20 m grid, PNG from the Process API, cached under `data/raw/s2_rgb/`. A plain 2.5x
  gain was tried first and left the forest almost black. Measured on the local database with Janne's seeds:
  5 unexplained events, 10 images of 54-58 x 80-90 pixels, 8-10 kB each; on S-055 the right-of-way shows bare
  patches in 2026 that were green in 2025. The seed events are simulated, the images of their real spans are not
  (`simulated = false` on the image row). 2 new unit tests, 23 in all.

- P-10 done, late Friday evening (Saturday morning's first task, started early): `gg-events` turns each span's newest
  real observation into an event (`engine/src/ggengine/events.py`, pure and deterministic). A span the layer could
  not check is `unchecked`; a checked span with a change is `unexplained` until the explainers run; no change, no
  event. p is the share of the line's checked spans with at least as much changed area in the corridor, the score
  ln(1/p), the hybrid threshold tau from N * P(S >= tau) <= C_a (exact for one layer, the Gamma tail by bisection for
  more), the operator's weight added as ln(c / mean c); spans that tie at the threshold all pass. The hybrid queue
  gets an image first when i / n < q * k (n is the unexplained residuals inside one 5 km image) and a visit
  otherwise; the maintenance queue and an unchecked span wait for the free look when a future pass is known. Every
  event carries all three options in `action_costs`; waiting costs the time to the pass in ESA's plan plus the
  data's delay (24 h, the upper bound of ESA's Fast-24h timeliness), which finishes P-8. Events are written in place
  by span and layer, only when a field the engine owns differs, and never deleted; an event an explainer has settled
  is left alone, and a change no longer observed stays and is listed in the run's summary. `gg-layers s2` updates its
  observations in place too, because events point at them. The parameters per readiness level are in
  `data/cost_params.json` (estimates inside the team's ranges of 27.11., marked so) and loaded into `cost_params`,
  which nothing filled before. The Sentinel Hub client now counts its requests and the processing units billed.
  Measured on the local database (27.11. 20:50 UTC, level `normal`, capacity 3): 131 spans observed, 130 checked,
  74 events: 3 `unexplained` in the hybrid queue (S-111 1.04 ha, S-042 and S-053 0.80 ha each, tau 3.769), 70 in the
  maintenance queue, 1 `unchecked` (S-062); recommended: an image 3, the free look 71, known in 79.9 h (the pass on
  Mon 30.11. 04:45 UTC plus 24 h). A second run at the same time wrote nothing (74 unchanged), and `ledger_verify()`
  checked 91 links with none bad. The limit, said as it is: p ranks this run's spans against each other, so the
  hybrid queue holds its capacity by construction; a baseline of earlier summers (P-11, decision P6) would make it a
  measured false alarm rate. 17 new unit tests, 40 in all.
- `gg-layers images` for the engine's events: 78 unexplained events (73 of the engine, 5 seed rows), 156 images
  written, 52-78 x 62-102 pixels of 10 m; 140 Process API requests (the rest came from the cache), 115.2 processing
  units, 12 minutes. On S-111 the pair shows the changed patches inside the right-of-way.
- Seen in the browser on Petri's machine (the API from `api/` run with uv against the local database, the pages of
  `web/` served unchanged): the control room lists the engine's events beside the simulated seed rows (131 spans,
  81 with a change, 75 unexplained, 2 unchecked), the map colours the spans by state, an event's reasoning opens
  with its numbers, an unchecked span offers the free look with its delay, and the comparison slider shows the real
  Sentinel-2 pair. This is the content of Saturday's 13:00 gate on one machine; the Compose stack on both machines
  is still to do. Janne's test picture of the slider was a simulated seed image (40 x 40 drawn cells of 10 m); a
  real pair is as coarse, because 10 m is what the free data resolves, and the sharp image is the one that is paid for.
- Fingrid's second expert (Friday evening, told by Petri): a mapping with ICEYE once a year, possibly partly funded
  through an EU project, was not ruled out, and the interest was above all in false alarms. Recorded in the Atlas
  thread; decisions T37, T38 and P6 are drafts.
- P-2, the monthly-mosaic part, near midnight: `gg-layers s1` (`engine/src/ggengine/radar.py`). Each pixel of the
  47 mosaics is compared with itself: the normal is its own median of each calendar month over the baseline (to
  8/2025, 34 months), the spread is how well its other years predict a month (median spread 0.86 dB in VH, 0.80 dB in
  VV), and z is taken for the 13 months 9/2025 to 9/2026. First measured, then built:
  - Felling beside the line lowers VH by about two standard deviations by May to July 2026 (mean z -2.0 to -2.3) and
    VV by about 1.5; in monthly mosaics it stays darker into September, it does not turn brighter in autumn.
  - Clearing in the right-of-way does not show in VH (as the night's exploration found) but raises VV from June on
    (against unchanged right-of-way +0.7 standard deviations in June, +1.0 in July, +1.4 in August and September),
    which the exploration did not look at.
  - The forest strip is a poor reference for the open right-of-way: unchanged right-of-way pixels read up to +1.0
    standard deviations in February and +0.7 in August against it. The reference is therefore the same kind of
    ground in the neighbouring spans (60 on each side, the span itself left out), month by month.
  - The score sums the months of VV and VH with signed weights (the mean z where Sentinel-2 saw change minus where
    it saw none, learned with the evaluated span left out) and is scaled by the unchanged pixels of the other spans.
    A pixel is flagged at 2.5, patches under 3 pixels are dropped, and the span's measure is the flagged area in
    its corridor.
  Measured on the demo line, each span scored without its own labels: in the right-of-way 29% of the 607 pixels where
  Sentinel-2 saw change are flagged against 3.1% of the 8,182 where it saw none (38% and 5.4% at 2.0); beside the
  corridor 54% of 756 against 2.4% of 22,523. Per span: all 131 checked, 49 flagged (12.2 ha); of the 73 spans with
  Sentinel-2 change the radar confirms 40 and is silent on 33, and it flags 9 of the 58 others. The result does not
  hinge on the reference window (8, 20 or all spans: 27-29% against 2.9-3.1%). Said as it is: the labels are
  Sentinel-2's own, so "false" here means "not seen by Sentinel-2", and the weights come from the same line and year.
  About 11 seconds for the line, no new download.
- The radar in the event (`events.py`): a confirming source that checked the span adds ln(1/p) to the score, the
  threshold is taken for that number of sources (3.769 for one, 5.666 for two at capacity 3), and the event's p is the
  chance of a score that high with no change (the Gamma tail, Fisher's combination). The radar never raises or clears
  an event alone (decision P7, a draft). On the local database: 74 events as before, 40 unexplained ones confirmed by
  the radar; the hybrid queue at `normal` is now S-111 (1.04 ha and 0.56 ha by radar, p 0.0017) and S-056 (0.40 ha
  and 0.76 ha, p 0.011), and S-042 and S-053, which only Sentinel-2 saw, moved to the maintenance queue. A rerun wrote
  nothing; `ledger_verify()` checked 165 links, none bad. 17 new unit tests, 57 in all.
- P-3, the map part, just before midnight: `gg-terrain` (`engine/src/ggengine/terrain.py`) fills each span's
  `water_share`, `wet_ground`, `walk_min_from_road` and `visit_cost_eur` from the MML topographic database sheets
  already on disk (classes checked on the sheets: lake and river areas 36200 and 36313, bog and paludified ground
  354xx and 35300, car roads 12111 to 12141). Wet ground is at least a quarter of the corridor on bog or paludified
  ground. The walk is the shortest straight path from a car road to the span that crosses no water, 1.3 times the
  straight line, at 4 km/h on dry ground and 2.5 km/h on bog; the visit costs the level's dedicated visit plus a
  crew of two at 60 EUR an hour each for the walk there and back (all estimates, in `data/cost_params.json`). A
  span whose corridor is at least half water is `unchecked` in `events.py`, whatever was measured on the rest.
  Measured on the demo line (113 water areas, 1,795 wet areas and 3,459 car road pieces near it, 4 seconds): water
  is 2.1% of the corridors and touches 13 spans; one span, S-062, is mostly water (84%) and is the same span the
  Sentinel-2 layer could not check; 34 spans are on wet ground (17% of the corridors' area); the walk is 71 m at
  the median and 895 m at the longest, 127 of 131 spans within 500 m of a car road, 1.6 minutes at the median and
  17.5 at the longest; no span lies across water. The visit cost runs from 650 to 720 EUR (median 656): on this
  line the terrain moves the price of a visit by at most 11%. The exploration's figures with its own definitions
  were 2.3% water and 96% of towers within 500 m. Water matters little to what the layers flagged: 0.08 of the
  24.3 ha of Sentinel-2 and 0.02 of the 12.2 ha of radar lie in or within 10 m of water (one span), so the radar
  gets no water mask. Events rerun: the same 74, each with its span's own visit price; a second run wrote nothing
  and `ledger_verify()` checked 239 links, none bad. Not done: radar shadow and layover from the elevation model
  (`span.radar_visible` stays empty). 10 new unit tests, 67 in all.
- The code channel between the two coders' sessions (a pull request of its own, waiting for Janne's OK): installed
  from the package made on Petri's side during the event, with the channel's address moved to an environment
  variable so no Atlas address is in the repository. A real call worked from Petri's machine; hooks see the key
  and the address only from the `env` block of the user-level Claude Code settings, not from the shell profile.
- Seven explorations ran overnight outside the repository (decision T21); nothing from them is copied
  in. Sentinel Hub about 1,370 PU and openEO about 105 credits in total, within the free month.
- Sentinel-1 per pixel at 10 m (T18): with two orbits kept apart (ascending 160, descending 51) and a
  season-signed score, 81% of 27 Sentinel-2-confirmed harvests at 10% false alarms per forest
  stand-year (leave-one-out interval 63-96%), against 63% for the 20 m monthly-mosaic stand median.
  Not statistically certain (about 8% chance of no gain). The gain is in stands under 3 ha (85% against
  60%). RADD's plain rule finds 22% here because a clear-cut is darker than forest in spring and
  brighter in autumn. Alerts come mostly in March to June: median 262 days from the start of the
  harvest window, so the radar is not a fast alarm. Whole line, two orbits: about 106 PU a year plus
  about 320 PU once for the three-year normal.
- Explanation rate (T20) on the demo line, Sentinel-2 summer 2025 against summer 2026, 884 cells of
  100 m by 100 m: 140 changed cells (48.2 ha). Open data explains 44% of the cells and 58% of the area;
  beside the corridor 92% of the area, inside the right-of-way 27%. The unexplained 18.2 ha lies on
  the parallel 110 kV line (km 12.6-44), probably the grid company's own work; with the operator's own
  work list (simulated) 96%. Of 182 declarations valid in the period, 37 (20%) showed change. The
  number depends on the positional tolerance (0 m: 26% of cells, 10 m: 44%, 20 m: 48%). Sentinel-1
  monthly mosaics with a per-pixel baseline find 64-78% of the changed cells beside the corridor at
  5-20% false alarms, but not the right-of-way clearing (2 of 82).
- Coherence: 6-day pairs (Sentinel-1C/1D) in a wet November on the demo line separate nothing (AUC
  0.51-0.63). In Lapland, frozen pairs without fresh snow separate open clear-cuts (AUC 0.83-0.95, 7
  clear-cuts); snowfall, thaw and rain take every surface to noise. A roadmap item, not Friday's engine.
- ESA's open super-resolution (OpenSR: SEN2SR, LDSR-S2) against MML's 0.5 m orthophoto 2024: no
  closer to the ground than bicubic interpolation; every label change the orthophoto could check was
  wrong (three "harvests" are standing forest in 2024); it draws false rims on lake shores. Not used.
  Side finding: the orthophoto shows the confirmed demo stand 23922075 was only partly felled (two
  openings and thinning). The MML orthophotos 2008-2026 are readable without a key from CSC's FUNET
  mirror.
- Open laser scanning and elevation (MML, SYKE, Metsäkeskus, Luke): the new 5 points/m2 point cloud
  is not open; a 2 m canopy height model from it is (scanned June 2021 on km 13.5-44, June 2024 on
  km 0-13), and the 2013 scan is. No radar shadow or layover anywhere on the line; terrain explains
  under 1% of radar noise; only water is noisier. 96% of towers are within 500 m of a car road. The
  2013 to 2021/2024 canopy difference confirms bracketed harvests (17 of 20 at 10% false hits, AUC
  0.96), but cannot confirm anything after the scan, including the demo stand. The right-of-way at
  km 17-27 widened by about 10 m on each side between 2013 and 2021.
- Grid-side signals: open data has no fault records for this line; Fingrid already locates faults to
  a few hundred metres with travelling-wave locators where installed, while impedance alone leaves
  kilometres. A simulated relay trip on the real first-snow night 23.11.2026 (21.0 km plus or minus
  2.0 km from Petäjävesi) gives a 12-span window; ranking by weather, tree height, change and access
  puts span 72 first and the top three hold 51% (41% by distance alone). Proposal only.
- Drones and public reports: a drone needs Traficom's operational authorisation (about 12 months),
  there is no U-space in Finland, and winter and GNSS interference limit it: a roadmap rung only. A
  public report needs no app: a QR code on the tower plate opens a form with the tower filled in
  (in use in Austria and Switzerland). Four concept images for the pitch, marked "Konsepti".
- Decisions answered on 27.11. from these results (`DECISIONS.md`): T16 and T17 decided, T22 to T29,
  P1 and P2 added. Petri chose the 10 m two-orbit radar layer from the start (P1, against the
  recommendation of monthly mosaics first); Timo decides on mentioning Fingrid's own satellite pilot
  after the interview with Fingrid's mentors (T29). `product.md`, `architecture.md`, `roadmap.md` and
  `BACKLOG.md` (P-2 to P-6) follow the decisions.
- Atlas (27.11.): the night's results, the decisions and the questions for Fingrid's mentors as a
  document for the team; a "Muutos sopimukseen" line to Janne asking his OK; Timo asked to decide on
  mentioning Fingrid's own satellite pilot; four concept images for the pitch shared, marked
  "Konsepti". Nothing committed or pushed.
- Morning check (09:35): the repository `JannePiiroinen/GridGuard` is still public, empty and has no
  default branch; no open pull requests; the local commit guard refuses commits until 17:00. No
  answer from Janne in the Atlas thread since 25.11. evening.
- The database image: the official `postgis/postgis` is still amd64 only (tags 17-3.5, 17-3.6 and
  18-3.6 checked); `imresamu/postgis:17-3.6`, the multi-arch build by the docker-postgis maintainer,
  has linux/arm64. Pulled on Petri's MacBook Air (digest `sha256:ad502214bf88...`, 232 MB compressed,
  960 MB on disk) and smoke-tested in a throwaway container: PostgreSQL 17.7 on aarch64, PostGIS
  3.6.1, an EPSG:4326 to EPSG:3067 transform works, about 27 MB of memory idle; the container was
  removed. The choice of image for `docker-compose.yml` is open for the first hour (shared file).
- Atlas: the questions for the SAR mentor rewritten after the night's measurements (seven open
  questions: whether the season-signed sign flip is physical, how to combine orbits after the third
  orbit lowered the honest result to 52%, whether the right-of-way clearing is visible in C-band at
  all, the weather-state labelling, speckle filtering, the winter alert delay, and the ICEYE mode for
  the residual). The Atlas timeline rewritten from its 25.11. state (version 3): the preparation items
  done, the passed Checkpoint 1 milestone out, the night's decisions as items on Friday to Sunday,
  three waits on Janne (the repository private, his machine and dry run, his own CDSE and MML
  credentials) and two decision requests (Janne's OK to the contract change, Timo's call on Fingrid's
  satellite pilot). Atlas refuses a partner's name in the third person in the timeline, so the items
  name the area ("Palvelu ja käyttöliittymä", "Pitch-puoli") and the person shows on the waits and
  requests.
- Two independent reviews outside this session's context (reports kept outside the repository): a
  CASSINI judge's review of the plan (9 of 15: relevance 3, innovation and value 3, team 3) and a rival
  team's entry designed from scratch (a GNSS integrity "lie detector" from open train, ship and
  aircraft data with Sentinel-1 as the referee). Checked against the sources: the simulated own work
  list explains any loss inside the corridor by definition, so its 96% is not a measured result; 18.1
  of the 28.0 explained hectares are purpose-code-5 declarations that read as land use for the planned
  new line; the organiser's Finland page lists the local challenge "Resilient Finland - Space-enabled
  Critical Infrastructure and Command in a Hybrid Crisis" under main challenge 1 (so the Taikai
  category is right) and Sunday "13:00 CEST Local deadline", "13:45 CEST Local Pitches".
- Decisions answered from the reviews (`DECISIONS.md`): T30 (Sunday planned for the 13:00 Helsinki
  reading until the organiser confirms: numbers 09:00, freeze 11:00), T31 (after Saturday's gate the
  crisis moment and a real Galileo OSNMA check on a recording instead of the fault window and the
  public reports, which become roadmap items), T32 (the pitch's numbers in their honest forms), P3
  (monthly mosaics first, the 10 m two-orbit layer after the gate; reverses P1). `roadmap.md`,
  `BACKLOG.md` (P-2, P-4 to P-6), `product.md` and `BUILD_INFO.json` follow. The shared files
  (`architecture.md`, `CLAUDE.md`'s freeze and submission times) wait for Janne's OK.
- From the rival entry (decisions T33, T34, P4, P5): the pitch's spine is "nothing is believed from a single source";
  two engine items for Saturday, the explainer consistency check (P-7) and the next free look from ESA's Sentinel-1
  acquisition plans (P-8); the grid as its own clock is a roadmap rung and a question for Fingrid's mentors, because
  Fingrid's 10 Hz frequency archives end at 2026-09 and no independent station measurement exists this weekend.
  Checked: the acquisition plans include Sentinel-1D for 17.11.-7.12.2026; OSNMAlib and FGI-OSNMA are validated
  against the official OSNMA test vectors (the public key changed to ID 2 on 10.12.2025). Proposed to Janne in
  Atlas: the "line weather" symbol row in the morning list and a sharing dial beside the readiness level.
- T30 reversed by Petri the same day: the deadline is Sun 14:00 Helsinki as the organiser's page states (Central
  European times); numbers 10:00, freeze 12:00, pitches 14:45. Taikai's team members checked by Petri.
- Janne approved the contract change in Atlas Connect at 09:56 (all five points) and made the repository
  private (checked 10:57). The reduced four-point version after T31 is a subset of what he approved; the
  crisis moment view replaces the fault bar in his part after Saturday's gate. Atlas timeline version 5:
  the repository wait closed, the approved request text kept as he decided it.

### Janne

- The Docker Compose skeleton (S-3): `db` (PostgreSQL 16 with PostGIS 3.7 from the Debian packages,
  native arm64), `api` (FastAPI, `GET /health` only) and `web` (MapLibre GL JS 4.7.1, a dark map over
  Finland, the health in the bar). Compose mounts Petri's `db/migrations` as the init folder, so
  an empty volume gets the schema and the ledger on the first start; the database's health check asks
  over TCP, so the API starts only after the migrations have run. Petri's 31 database tests pass on
  this image. Measured on the MacBook Pro M3
  (8 GB) at about 18:40: `docker compose up --build` starts all three, `db` healthy in about 6 s;
  `/health` gives `db: true`, and `db: false` within 0.1 s with the database stopped; idle memory
  db 23 MB, api 40 MB, web 7 MB (limits 768, 256 and 64 MB); images 699, 174 and 50 MB.
- The control room's before and after comparison (decision T36, on #13's `event_image`): `GET
  /events/{id}` lists the event's images with their period, source, attribution and four corners in
  EPSG:4326 (from the EPSG:3067 footprint); `GET /events/{id}/image/{kind}/{role}.png` serves the PNG
  with its SHA-256 as the ETag (304 on a repeat). The reasoning view lays the pair on two synced maps
  and clips the after one at a line the person drags (mouse, touch, arrow keys), pixels shown
  nearest-neighbour, the change, span and corridor drawn on both. Seed: `db/seed/003_demo_images.py`
  (run in the api container by `db/seed.sh`) makes a 40 x 40 pixel, 10 m pair for each simulated
  unexplained event, marked simulated. Checked over CDP, online and isolated: both images load, a drag
  moves the line to 25%, ArrowRight to 30%, the two cameras stay together.
- The control room decides (on #15's `action` table): `POST /events/{id}/action` appends a person's
  decision under the readiness level in force and returns its ledger number; every event carries its
  latest action; `GET /events/{id}` lists them all; `GET /tasks` is now the events whose latest action
  is `dispatch` or `route`. The reasoning view has the buttons (wait for the free look, order the
  image, add to a planned route, send a crew now), needs the person's name, and shows the decision and
  the earlier ones; the queue cards show it. Seed: `db/seed/002_demo_actions.sql` (one crew sent, one
  image ordered, simulated). The demo path walked end to end in headless Chrome over CDP: the control
  room sends a crew to S-063 (refused without a name, then ledger #18, the earlier seed decision kept),
  the morning list shows it, the phone lists the task and confirms the change, the control room sees
  the report. 31 API unit tests.
- The look follows Fingrid's public visual language (read from fingrid.fi's stylesheet): light, white
  panels on `#F3F6F8`, slate text `#3D5560`, Fingrid red `#D4121E` for unexplained change, teal
  `#009996` for explained, 10 px corners, Inter (served from the web image). GridGuard keeps its own
  name and mark; no Fingrid logo or name is used. Checked over CDP: the operator view (131 spans,
  fonts loaded), the reasoning view and the phone walk-through (online, offline reload, sync) all
  render in the new look.
- Contract change for the control room's actions (asked by Petri in the thread, 27.11. evening):
  `db/migrations/004_action.sql` adds `action` (event, action, who, when, why, readiness level,
  simulated), append-only, chained in the ledger as a fifth kind; `architecture.md` adds the table,
  `GET /tasks` and what `POST /events/{id}/action` writes. `db/tests/test_action.sql`: 10 checks.
  Measured with `db/test.sh` on the Compose image, also together with #13's `003_event_image.sql`:
  every database test passes.
- The field engineer's phone view (`field.html`, decision T36): today's tasks with only the place, the
  towers and what to check; a small map; the tower number as the primary location with the phone's
  GNSS accuracy beside it; three answers and a note. Each report gets a phone-made `client_id`, waits
  in an outbox on the phone and is sent when the network returns; a service worker keeps the page
  openable offline. API: `GET /tasks` (until actions are stored: unexplained events recommended for a
  visit or in the hybrid queue) and `POST /reports` (201 the first time, 200 on a repeat, 409 for an
  id reused on another event). Walked through in headless Chrome over CDP at 390 x 844: a report
  online; the network cut, the page reloaded from the phone's cache with the task list, a report
  saved offline; the network back, it synced on its own; both rows in the database once, the device
  and server times apart, the ledger verifying over 18 rows. 23 API unit tests.
- The event reasoning view (`event.html?id=`, opened by clicking a span or from a queue card's map
  popup) on `GET /events/{id}`: the span on a small map with its corridor, reference strip, the
  observed change and every explainer touching them; what was measured (area, change against the
  reference strip, data age, p, score, readiness level); why it is in its state (the explainer, each
  rejection reason, or the disturbance that leaves it unchecked); the three options with price and
  delay, the recommended one marked; the crew request from a fixed template; every field report kept
  side by side; the ledger link. An unchecked event never reads as a change. Checked over CDP on an
  unexplained, an explained, an unchecked and a two-report event, online and isolated.
  `POST /events/{id}/action` is not built yet: the contract has no table for actions.
- The operator view from `docs/ui-design.md` (written from Janne's pre-event mockups; no mockup markup
  copied): the top bar (line, data age, readiness level, online state, a SIMULATED badge), the funnel,
  the hybrid and maintenance queues with each event's reason, recommended action, price and data age,
  and the map coloured by each span's latest state (unchecked dashed) with a legend. New routes:
  `GET /events`, `GET /queue/maintenance`, `GET /queue/hybrid`, `GET /readiness`. IBM Plex is served
  from the web image (checksums pinned). Checked in headless Chrome over CDP at 1440 x 900, online
  and isolated: 131 spans rendered, funnel 131 / 12 / 5 / 5 / 2, five queue cards, fonts loaded. 15
  API unit tests.
- Seed rows (S-2, Janne's part): `db/seed/001_demo_events.sql`, applied by `db/seed.sh` on top of
  the loaded line, all `simulated`: one readiness row (normal), 12 events on real spans (5 explained,
  3 unexplained in the maintenance queue, 2 in the hybrid queue, 2 unchecked), their 12 observations,
  8 explainers (two explanations rejected: wider than declared, before the declaration), and two field
  reports on the same event. `action_costs` is `{"<action>": {"eur", "delay_h"}}` for wait_free,
  image and visit. Measured: `ledger_verify()` passes over 15 rows; a second run changes nothing.
- The map shows the line and its spans (J-1): `GET /spans?bbox=` serves the spans as GeoJSON in
  EPSG:4326 with the terrain fields and the next free pass (400 with the reason for a malformed box,
  503 without the database); the web draws them, fits the view to the line and shows a span's id,
  towers, voltage and criticality (marked simulated) on hover. Measured with Petri's grid loader
  (#4) run into the local database: 131 spans, all rendered in headless Chrome over CDP both online and
  with every host but localhost unresolvable; a 25-span subset for a bbox. 9 API unit tests.
- The map works isolated (Petri's review of #3): MapLibre GL JS is fetched into the web image at
  build time with pinned SHA-256 checksums (the same on unpkg and jsDelivr), and when CARTO's style
  does not answer within 3 s the map starts on a plain dark background. Checked in headless Chrome
  with every host but localhost unresolvable: the map, its controls and the health bar render.
- `/health` returns `status` and `db` for now, not yet the contract's fields (`mode`, `data_age_h`,
  `ledger_head` and the rest), which need the tables.

## 26.11.2026 (before the event, documentation only)

### Petri

- The documentation frame prepared, in the model of the earlier entries: `CLAUDE.md` with the
  practice for two coders in one repository, the README's frame, and `docs/` (product, architecture
  with the contract from the Atlas plan, decisions, state, backlog, roadmap, this changelog, lessons).
  No code.
- Measured: the repository `JannePiiroinen/GridGuard` is empty and public; Petri's account has write
  rights; a push would go through (`git push --dry-run` from a throwaway clone, nothing sent).
- Decisions T1 to T14 answered (`DECISIONS.md`). T8 was changed: a way to stay in sync, which became
  T10 (each person's own status document in Atlas, rules in `CLAUDE.md`).
- After a review against the theme and the Rules of Contest, the line was widened to dual use (T11 to
  T14): three readiness levels in the engine and the demo, Kinéis and Galileo shown, and the boundary
  against "too security-sensitive" written into `product.md`. `architecture.md` carries the proposed
  fields and routes for the first hour.
- Timo's question on critical nodes and cascading faults answered (T15): the operator's own
  criticality weight is an input, never computed by GridGuard and never leaving the isolated box.
  `product.md` and `architecture.md` updated; the plan PDF in Atlas is version 2.
- Demo data checked from the browser and open interfaces, no code: a candidate section (Fingrid's
  400 kV line south from Petäjävesi, about 44 km) and a cluster of declared clear-cuts next to it
  (`BACKLOG.md` P-1). Measured: 1921 forest-use declarations since 03/2025 in the line's box, 65
  within 80 m of the line. Not yet checked: whether the clear-cuts were harvested and show in
  Sentinel-1 (PRE-6).
- Satellite check of the candidate (PRE-6), by hand in the Copernicus Browser: three declared
  clear-cuts next to the line still look like forest in Sentinel-2 up to 30.9.2026. A declaration is
  not a harvest; the measure against declarations is questioned (T16, draft). Sentinel-1 not yet
  checked, because no harvested clear-cut next to the line has been confirmed yet.
- Measured by hand (Copernicus Browser statistics, one polygon): a stand declared on 25.11.2024 next
  to the line shows a Sentinel-2 moisture-index drop from about 0.45 to about 0.28 between summers
  2024 and 2025, but its Sentinel-1 VV and VH means show no visible persistent step (VH about
  -14 dB in both summers). The single-pair radar layer is the plan's main technical risk; it is
  tested on Friday with multi-date means against Sentinel-2-confirmed harvests (`BACKLOG.md` PRE-6).
- Disk freed from 13 GB to 36 GB (caches, an unused Docker volume of another project, the iOS
  simulator runtime, Chrome's on-device model), with Petri's permission for each. Found: the Mac
  has 8 GB of memory, so Docker stays at about 4 GB and heavy radar processing stays on the
  Copernicus side. Times confirmed: start Fri 17:00, submission Sun 14:00.
- A confirmed harvest next to the line found for the demo (2.9 ha, declared 3/2022, harvested in
  winter 2022-23 by the Sentinel-2 moisture index, also visible in Google Maps). Its Sentinel-1 VH
  mean shows no summer step either; the screen satellite is put to a decision (T17, draft). Terms
  fixed in `CLAUDE.md`: pitch, stage demo and hands-on demo.
- The confirmed stand checked against Global Forest Watch (tree cover loss 2022-2024 at the same
  place). Sentinel-1 monthly mosaics differenced by hand: some excess change at the confirmed stand
  (more in winter than in summer), none at the second stand; whole-frame winter shifts show why the
  reference strip is needed. T16 now names Global Forest Watch as a second independent reference.
- RADD Europe (Sentinel-1 forest disturbance alerts, Wageningen and GFZ, CC BY 4.0) checked in its
  viewer: it covers Finland and has a high-confidence alert dated 21.11.2022 at the confirmed stand.
  So Sentinel-1 sees the harvest per pixel; the earlier polygon means diluted it. Decisions T18 to
  T21 recorded (per-pixel baseline, open explainers first, explanation rate as the headline,
  exploration before the event allowed outside the repository).
- Open explainers inventoried (T19): 21 sources checked, 15 live endpoints, listed with access and
  dates in `architecture.md`; the explainer kinds of the contract are widened as a proposal for
  the first hour.
- Compute route and weather for the per-pixel baseline checked (T18): history from the Sentinel-1 IW
  Monthly Mosaics through the Sentinel Hub Statistical API, raw 10 m only for recent months; weather
  from FMI's 1 km daily grid and WFS gusts, with the flag rules written into `architecture.md`.
- First test of the own-baseline idea (T18), exploration outside the repository: Sentinel-1 IW
  monthly mosaics through the Statistical API for 5 stands, 2017-2026, against the mean of three
  forest controls, with a per-calendar-month baseline from the years before the harvest. Harvest A
  (RADD alert 21.11.2022): before the harvest the stand's VV was 0.3-0.5 dB above the controls each
  summer, after it the offset vanished; VV z at or below -2 in 75% of summer and 80% of frozen
  months after the harvest (VH 44% and 60%). Harvest B (only a Sentinel-2 drop): no signal, its
  harvest is not confirmed. One control drifted down after 2022 (VH z at or below -2 in half its
  months), so the false alarm rate needs a larger sample. Units checked: the mosaics hold linear
  gamma0 (forest VV about -8 dB, VH about -13 dB).
- Sentinel-1 coherence checked (exploration): CDSE's openEO offers a server-side process
  `sentinel1_sar_coherence` (SNAP, 20 m GeoTIFF, one burst a run, VV or VH, baseline in 6-day steps)
  on the same CDSE account; ASF HyP3 multi-burst InSAR is the alternative but needs an Earthdata
  account, an approval of up to two business days, and its jobs are publicly visible. Over the line,
  winter 2025-26 has only 12-day Sentinel-1A pairs; 6-day 1C/1D pairs start in October 2026.
  Published evidence: clear-cuts separate well in some conditions, but a 12-day Sentinel-1 study in
  Estonia found only about 41% of true loss per pixel, and rain or wet snow mimics change.
- Coherence measured (exploration): openEO `sentinel1_sar_coherence` on CDSE, burst 327189 IW2
  (descending 153), VV, 12-day pairs, 10 m output, about 14 minutes a job. January 2022 (two pairs)
  and January 2024 (one pair): the median coherence inside every stand was 0.25-0.32, forest 0.28-0.31
  and stands harvested before the image 0.29-0.31, the confirmed harvest 0.25-0.29 before and 0.32
  after. No separation at 12 days in January; the values sit near the estimator's floor for a
  10 x 2 window. Six-day pairs (Sentinel-1C and 1D, from October 2026) are untested.
- Measured on the demo line (exploration, T18): 109 unique regeneration-felling stands within 100 m
  of the line. Sentinel-2 summer moisture index labels 34 as harvested (27 in 2020-2025), 63 as
  ambiguous and 27 as stable forest (162 stand-years). Sentinel-1 monthly mosaics, polygon median,
  own per-calendar-month baseline against the forest median, season-signed score with leave-one-out
  weights: VH detects 44% of the harvests at 5% false alarms per forest stand-year, 63% at 10% and
  67% at 20% (VV+VH 44%, 59%, 70%). VH separates best in February, June, April-May, December and
  March; January and August-October are weak. Only about a third of the declared stands show a
  clear harvest, which supports T16.
