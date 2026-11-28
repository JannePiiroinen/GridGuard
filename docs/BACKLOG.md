# GridGuard BACKLOG

**The only list of open code tasks.** The team's items by phase and person are on the Atlas
timeline of `cassini-2026` (decision T8); a row here is a code task or a machine task that the
timeline does not carry. [`BUILD_INFO.json`](BUILD_INFO.json) tells the **state**,
[`CHANGELOG.md`](CHANGELOG.md) **what was done**, [`roadmap.md`](roadmap.md) **the gates**,
[`DECISIONS.md`](DECISIONS.md) **the open decisions**.

**Rules:**
- One section per person and one shared section. A session adds and removes only its own rows; a task
  for the other person is a line in the Atlas thread.
- A finished row is **removed** here and recorded in the CHANGELOG in the same session.
- Before listing a row as open, check that it is not already done. An uncertain row is marked
  *check*, never left quietly open.

## Before the start (no code)

| Code | Who | Task | Why / notes |
|---|---|---|---|
| PRE-1 | Janne | Decide the repository's visibility with Petri and switch it before the first push. | Decision T1. Only the admin can switch it. |
| PRE-2 | Janne | Clone the repository on his event machine and check that a push would go through (`git push --dry-run` from a throwaway clone with an empty commit). | Petri's was checked on 26.11.2026. |
| PRE-4 | Petri, Janne | Pull the database image before the venue's network is shared by everyone, and keep the local stack small. | Petri's MacBook Air has 8 GB of memory, so Docker keeps about 4 GB: a native arm64 PostGIS image instead of amd64 emulation, and heavy Sentinel-1 processing on the Copernicus side (openEO or Sentinel Hub), not in local rasters. Pulling a public image is not code. Petri's side done 27.11.2026: the official `postgis/postgis` is still amd64 only, so `imresamu/postgis:17-3.6` (multi-arch, by the docker-postgis maintainer) is pulled and smoke-tested (`CHANGELOG.md` 27.11.). Open: Janne's machine, and the image for `docker-compose.yml`, fixed in the first hour. |
| PRE-6 | Petri | Check in the Copernicus Browser that the candidate clear-cuts (P-1) were harvested (Sentinel-2) and whether they show in Sentinel-1 before and after. | *check*: checked on 26.11.2026 with Petri's CDSE login. Three declared clear-cuts next to the line (12.3 ha declared 07/2025, 7.3 ha 01/2024, 6.2 ha 07/2024) still look like forest in Sentinel-2 NDVI up to 30.9.2026; the 6.2 ha stand's summer NDVI fell only from about 0.8 (2024) to about 0.7 (2025, 2026), no clear harvest. A declaration is not a harvest (Metsäkeskus says so too), so a harvested clear-cut still has to be found before Sentinel-1 can be checked. A fourth stand (3.5 ha, declared 25.11.2024, 27 m from the line, about 62.055 N 25.108 E) shows a Sentinel-2 moisture-index drop from about 0.45 (summer 2024) to about 0.28 (summer 2025), consistent with a harvest in winter 2024-25 (true colour did not render, so not confirmed by eye). Sentinel-1 over the same polygon (ascending, VV and VH gamma0 in dB, 2023-2026): seasonal swings (frozen winters lower), but no visible persistent step between summer 2024 and summer 2025 (VH about -14 dB in both). So a single summer pair may not separate a clear-cut in C-band: the engine must be tested on Friday with multi-date means before and after, VH and VV, against Sentinel-2-confirmed harvests, and the SAR mentor asked first. A confirmed case for the demo (26.11.): stand 23922075, 2.9 ha clear-cut declared 22.3.2022, 21 m from the line at about 62.1045 N 25.1067 E (about 24 km from the south end); Sentinel-2 moisture index fell from about 0.48 (summer 2022) to about 0.25 (summer 2023), and the Google Maps image shows it harvested. Its Sentinel-1 VH mean (ascending) is about -13.5 dB in both summers; only the winters dip. Two harvested stands now show no summer step in C-band at polygon level. Later the same evening: the confirmed stand is also tree cover loss 2022-2024 in Global Forest Watch (Hansen, Landsat 30 m), a fourth independent source. Sentinel-1 IW monthly mosaics (RGB ratio), differenced and contrast-stretched from screenshots: at the confirmed stand the mean change was about 1.4 times the controls in summer (August 2022 against August 2023) and about 1.7 times in winter (February 2022 against February 2024); at the second stand (harvest winter 2024-25, Sentinel-2 only) there was no excess, and the winter frames shifted as a whole with the snow. So multi-month means and frozen-season pairs help, and a local reference (the reference strip) is needed to cancel the whole-frame shift. For Friday: find the reference harvests systematically (Global Forest Watch loss years and the Sentinel-2 moisture index over every declared stand near the line), then measure Sentinel-1 on dB values, not on screenshots. RADD Europe checked in its viewer (26.11.): it covers Finland, licence CC BY 4.0, alerts 1.1.2020-17.11.2026 at 10 m with a date and a confidence, access through a Google Earth Engine script. At the confirmed stand it has a high-confidence alert dated 21.11.2022 (25.111 E, 62.104 N), matching the Sentinel-2 drop: Sentinel-1 does see this harvest with a per-pixel method, the polygon mean diluted it. This supports T18. Programmatic access (26.11., from the viewer's source): Google Earth Engine asset `projects/wurnrt-raddeurope/assets/01_NRT/00_Operational/V1_IC` (bands Alert: 2 low, 3 high confidence; Date: YYJJJ), weekly; needs a free non-commercial Earth Engine account that a person registers; public readability not yet tested. No Europe-wide download, WMS or tiles; Global Forest Watch carries only the tropical RADD. Inside the corridor RADD never alerts (non-forest in its mask). Next: the systematic test (T18) on about 200 declared stands within 100 m of the line, labelled harvested or not by a Sentinel-2 moisture-index drop between summers, with Sentinel-1 own-baseline z-scores per stand; gives the detection share and the false alarms on unharvested stands. Within the free 10,000 PU a month. Coherence test (next, exploration): openEO `sentinel1_sar_coherence` on CDSE for the confirmed harvest's burst, winter pairs before (early 2022, still 6-day with Sentinel-1B until 23.12.2021) and after (early 2024, 12-day), coherence inside the stand against forest controls; needs Petri's openEO login (device flow in the browser). Result 26.11.: 12-day January coherence did not separate harvested stands from forest (all about 0.25-0.32). Open: a 6-day pair from November 2026 (1C/1D) and a larger coherence window, before coherence is dropped or kept. Done in the night 26.-27.11. (exploration outside the repository, T21): the systematic test, the per-pixel baseline, the 6-day coherence and the explanation rate were measured; the numbers are in `CHANGELOG.md` 27.11.2026. Coherence goes to the roadmap. |

## Shared: the first hour on Friday

| Code | Who | Task | Why / notes |
|---|---|---|---|
| S-2 | Petri, Janne | Write the data model fixed in `architecture.md` (decision T35) into `db/` as migrations, with the `ledger_append` function and the seed rows. | Agreed in the thread 27.11.: Petri the tables and the ledger (done in `petri/db-schema`, 31 database tests), Janne Compose (his PostGIS Dockerfile) and the seed rows. |

## Petri

Order decided by Petri on 28.11. (decision T40): continuous monitoring first, then what a person sees.

| Code | Task | Why / notes |
|---|---|---|
| P-16 | The per-pass radar's history per span (each pass's evidence as observation rows, for the control room's chart), and the radar's pixels inside an alarmed part, so a declaration can be checked against where the change is. | Decision T40. P-2 names the part of the span, not the pixels. |
| P-12 | Cases instead of spans: unexplained spans at most two apart are one case, a run of at least five spans of clearing in an opening is one question to the maintenance planner, and a span whose change reaches beyond the corridor or is three times its run's usual size stays a case of its own. The kind of change as a label on the case. | Decision P8. After P-2, P-13, P-14 and P-15, if time is left. The exploration's figures (62 spans to 11 decisions) are recomputed by the engine first. |
| P-5 | The crisis moment on the engine side: the isolation test (no outbound connection, the engine and the database keep working), the outbound alert queue for Kinéis (16 bytes: alert fields and the start of the log's hash), the hash chain verified on stage. | Decision T31. Kinéis kit: what it does indoors and its delay, a fifteen-minute check at the venue before any code. |
| P-6 | A real Galileo OSNMA check on a recorded Galileo stream with an open library against the official test vectors: a genuine page authenticates, a modified one is refused; shown as a recording. | Decision T31. About 3-4 h. The library's licence and a public recording checked first. |
| P-4 | Further open registers as explainers through the same checks: field parcels first (they explain 3 spans in the corridor on the demo line), then completion declarations. | Decisions T19, T22, T32. |
| P-3 | Radar shadow and layover per span from MML's elevation model into `span.radar_visible`, and such a span to `unchecked`. | Decision P2. Not needed on the demo line; for hilly lines. |

## Janne

| Code | Task | Why / notes |
|---|---|---|
| J-2 | The crisis moment's control room: `GET /log/verify` with a verify button that shows the chain checked on stage, the Kinéis alert's state from `outbound`, and a rehearsed isolated run (network cable out: morning list, reasoning and phone keep working). | Decision T31, after Saturday's 13:00 gate. `GET /health` already gives `mode`, `alert` and `ledger_head`. |
| J-3 | `POST /readiness` (a person sets the level with a reason, chained) and the queues' `?level=` preview. | Contract; T12. |
| J-4 | `GET /cost`, `GET /stats/explained` and the cost calculator view. | Contract; the numbers come from the engine's run. |
| J-5 | A phone on the LAN needs HTTPS for the offline cache and the position (a browser allows both only in a secure context); decide before the stage demo whether the phone is a real one. | Found 27.11.: `localhost` works, plain HTTP over the LAN does not. |
