# GridGuard: the product

For whom, what, and what never. Source: the Atlas documents `CASSINI-2026-TOTEUTUSSUUNNITELMA` v2
and `CASSINI-2026-GRIDGUARD-SELVITYS` v2 (25.11.2026), and the decisions of 26.11.2026 in
[`DECISIONS.md`](DECISIONS.md) (dual use T11, readiness levels T12, EU space signals T13, the
boundary T14). Nothing here is locked before the team's approval.

## For whom

- **The inspection planner at the transmission system operator** (Fingrid), who decides where a field
  crew goes tomorrow. This is the user the demo is built for, at every readiness level. Before ordering
  an image or a visit, the planner looks at the reported change in the control room view: the before
  and after images side by side, compared by dragging a line across them (decision T36).
- **The field maintenance engineer,** who gets the task on the phone: only the place, the tower and
  what to check, and a confirmation that works without a network (decision T36).
- **When the readiness level rises, the operator's control centre and preparedness manager,** who set
  the level and need to know which parts of the line have been seen and which have not.
- **Authorities** (for example the security of supply organisations, and in exceptional conditions
  the defence authorities) get the shared picture the operator chooses to share.

## What

**One sentence:** every morning the inspection planner gets a short list of line sections that no
one can explain, with the price of every visit; when the readiness level rises, the same list from
the same program becomes the grid's protection.

**The core method (decisions T36, T40):** the whole transmission grid, about 15,000 km, is scanned whenever
free satellite data arrives: every Sentinel-1 overpass (on every km of the grid, a pass every 24 h median and on 95% of the grid at most
five days apart, from ESA's published plan) and every clear Sentinel-2 scene in the snow-free
season is compared as it arrives, and the control room shows when the next free look comes so a person can
wait for it or order a faster check; an anomaly is a change against each pixel's own normal for the season and
the ground state; it is screened by open registers, declarations and the operator's own work list; only
the unexplained residual at critical sites is investigated, with an image, a drone or a visit. The demo
line is one section of that grid. The hands-on demo shows all three users: the engine, the control room
view and the field engineer's phone view.

**Dual use (decision T11):** peacetime maintenance pays for the system, and the crisis capability runs
in the same program that is used every day. A capability that is not in daily use does not work in a
crisis.

- **Screen everything for free, explain the known away, pay only for the residual.** Two free
  satellites with different jobs (decision T17): Sentinel-2's summer change on snow-free ground, which
  also sees the narrow right-of-way clearing, and Sentinel-1 radar all year through cloud and darkness,
  which finds clear-cut sized change with a delay. Open Finnish registers (forest-use declarations,
  field parcels and the rest of the inventory) and the operator's own clearing and work list (decision
  T22, simulated in the demo) explain the ordinary change; only what stays unexplained costs imagery or
  a visit.
- **Three states for every finding:** explained (`explained`), unexplained (`unexplained`),
  unchecked (`unchecked`).
- **Two queues:** the maintenance queue (one layer near the line, attached to visits already planned,
  cheap) and the hybrid queue (several layers agree, a dedicated visit), each with its weekly capacity.
- **Three readiness levels (decision T12):** normal conditions, disturbance, exceptional conditions,
  the terms of the Security Strategy for Society. A person sets the level. The level changes the price
  of a miss, the queues' capacities, how far an explainer next to a critical span is trusted, and when
  an image is worth ordering; the list re-ranks and the reasoning says why.
- **The threshold is a cost decision:** the false visits must fit the capacity, and they are weighed
  against the price of a miss. At a higher level a miss costs more and the threshold falls.
- **Paid imagery only for residuals:** an ICEYE image is ordered first only when its price per residual
  is below the expected cost of a visit; the rule is shown with its numbers.
- **Works isolated:** the same system runs on a laptop with no network, and a field confirmation made
  offline is kept. When the networks are cut, the alert and the log's anchor leave through Kinéis
  satellite IoT (decision T13). Isolation is also how the operator's most sensitive knowledge, which
  spans matter most if a fault spreads, can weight the queues without ever leaving its own premises
  (decision T15).
- **Position without trusting a single signal:** the tower number is the field confirmation's primary
  location; Galileo is recorded beside it (real where the device can give it, otherwise simulated and
  marked), so a disagreement is itself information.
- **A tamper-evident log:** events, field reports and every change of the readiness level are a hash
  chain that anyone can verify.
- **Nothing is believed from a single source (decision T33):** the satellite checks the register, the register
  checks the satellite, Galileo authenticates the field position, and the free overpass says when the next check
  comes.
- **An explainer does not vouch for itself (decision P4):** a declaration explains a change only if the change
  fits it: inside the declared area, not before the declaration, of the declared kind. An inconsistent explainer
  leaves the residual unexplained and says why.
- **The next free look (decision P5):** every span shows when the next free satellite pass covers it, from the
  published acquisition plans, and the cost rule can say "wait for it" beside an image and a visit.
- **The crisis moment (decision T31, after Saturday's gate):** with the network cable out, the morning
  list and a field confirmation keep working on the isolated machine, the alert leaves through Kinéis
  satellite IoT, and the hash chain verifies.
- **Galileo authenticated (decision T31, after Saturday's gate):** a recorded Galileo stream is checked
  with OSNMA, Galileo's navigation message authentication: a genuine page authenticates and a modified
  one is refused. Shown as a recording.
- **On the roadmap, not built this weekend (decision T31):** where to start after a fault (ranking the
  spans in the distance window of a fault the operator's protection has found, decisions T23 and T24),
  and public reports without an app (a code on the tower plate opens a form with the tower filled in;
  a report raises a span, never explains a change, decision T26). Both are concept images in the pitch. The grid as its own
  clock (a substation's time checked against the published grid frequency, decision T34) is a roadmap rung.

## The measures

- **Explanation rate (decision T20):** the share of the changes near the line that open data explains
  without paid imagery or a visit. The headline number, shown as two numbers (decision T32): all open data, and without
  the grid company's own project. Measured in exploration on the demo line, summer 2025 against summer
  2026: 58% of the changed area by all open data (92% beside the corridor, 27% inside the right-of-way),
  of which 18.1 of the 28.0 explained hectares are declarations that read as land use for the planned
  new line; without them about 20%. The simulated own work list explains the right-of-way by
  definition, so its share is not given as a measured number. Measured again with the weekend's engine.
- Cost per km per year.
- False alarms per 100 km a year, counted from the findings a person dismissed with a reason (decision T38).
- Delay from a change to a verified event.
- Detection share against harvests confirmed independently (decision T16): a Sentinel-2
  moisture-index drop with Global Forest Watch loss, never the declarations, which only explain.

## What never

The boundary against the Rules of Contest ("applications that are too security-sensitive cannot be
awarded a prize"), decision T14. It is checked with the mentors on Friday evening.

- **Defensive and for the owner's use.** GridGuard protects the operator's own infrastructure. It never
  targets anything.
- **Never dispatches anyone by itself.** It ranks and prices; a person decides.
- **Never infers the readiness level.** A person sets it, and the change is in the log.
- **Never a sabotage claim.** The satellite does not see the actor; it sees change of the scale of
  preparation that no permit explains.
- **Never an acute alarm.** The satellite is a screen for change that is being prepared or has
  happened, with days of delay; the pitch says so.
- **Never profiles people.** Trust in an explainer looks at the time and place of declarations (for
  example a spike along the line), never at who filed them.
- **Never a public residual or criticality map.** Criticality comes only from the operator's own data;
  in the demo and in this repository it is simulated and marked. The residual map is a restricted
  output.
- **Never detects or announces a grid fault (decision T25).** For a fault the operator's protection has
  found, it ranks the spans in the distance window.
- **Never computes how a fault spreads (decision T15).** Which spans matter most if a fault spreads
  through the grid is the operator's own judgement. GridGuard takes it as a weight for the queues, never
  derives it, and the weight never leaves the operator's isolated box.
- **A disturbed explainer never explains.** If an explainer looks manipulated or abnormal, the residual
  goes to unchecked, not to explained.
- **Never claims what the resolution cannot see.** Sentinel-1 GRD is about 20 m: a clearing and a new
  road show, a single excavation does not.
- **Not in the demo:** vegetation growth and danger-tree maps (decision T6; tree height appears only as
  one reason in the fault ranking, decision T24), InSAR, EGMS, NISAR, IRIS², a language model, real OT
  or substation data, learned scoring, super-resolution (decision T28: tested against MML's
  orthophotos, no closer to the ground than interpolation), a real public report form. EGMS, IRIS²,
  Sentinel-1 coherence as a winter layer, drones as a funnel rung (decision T27) and corner reflectors on
  critical towers as a one-time cost (decision T36) are the roadmap.
- **Never shows simulated data as measured.** The signal and grid layers are simulated and marked, and
  so is Galileo wherever the device cannot give it.

## Why it is different from earlier pilots

The operator's earlier pilots tested vegetation, changes in the line area, third-party activity and
images of faults: the algorithms worked, but accuracy relative to price did not justify continuing.
They were judged on peacetime maintenance economics alone. GridGuard's difference is argued by price
(the cost funnel and the cost per visit), by Finnish open registers as explainers, and by the crisis
capability that rides on a system maintenance already pays for: readiness levels, isolated operation
and an alert that still leaves when the networks do not.
