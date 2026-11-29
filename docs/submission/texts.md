# GridGuard: the submission, exactly as submitted

The 12th CASSINI Hackathon, Espoo, 29.11.2026. The project was submitted on TAIKAI, on the team's project page
for "CASSINI Hackathons - Space for Peace and Resilience", category "Challenge #1: Cybersecurity for space-based
strategic enablers". Petri Korhonen (the project's owner on TAIKAI) saved the page at about 13:10 Helsinki time;
TAIKAI's submission deadline was 16:00 Helsinki time and the local one 14:00. The pitch deck was submitted
separately by Sami Malmi and is not in this repository (pitch material stays outside it).

The code the page links to is `main` as frozen at 12:00 (#82); after it only the licence (#83) and this record
were added. The commit that adds this record is tagged `submission`.

## Title

GridGuard

## Teaser

GridGuard watches every kilometre of the power grid on every free satellite pass. Open registers explain the known, so crews and paid images go only where no one can explain the change.

## Project website

https://gridguard.sunrisesoftware.app

## Source code

https://github.com/JannePiiroinen/GridGuard

## Featured video

https://youtu.be/jKtVassZJxI (the short tour of the control room's autodemo, recorded from #82, 1 min 59 s, no sound)

## Team on the page

Petri Korhonen (owner), Timo Oiva, Janne Piiroinen, Sami Malmi.

## Description

The text below was pasted into the page's description editor as Markdown.

```markdown
## Idea

Finland's power grid runs through forests and past fields. Something changes around it every day, and almost all of it has an ordinary explanation. GridGuard compares every free satellite pass with each pixel's own normal, explains the known change away with Finland's open registers, and shows the grid operator only what no one can explain. Paid images and crews are spent only there. In peacetime that makes inspection cheaper; in a crisis the same system keeps working when networks fail.

## Built and measured at the event

On two of Fingrid's 110 kV lines (42 km):

- 29 places with a change, 20 explained by open registers, 4 real sites for a person: a scrapyard, a gravel pit, a sand and storage yard and a farm yard, each with metal in the right-of-way.
- Open data explains 72% of the changes and 96% of the changed area.
- False alarms: 5 of the 9 findings that reached a person in 7 months; later free passes dropped 3 of them by themselves.
- Detection: 7 of 12 fellings beside the line (58%).
- The whole grid: a free Sentinel-1 look every 24 hours at the median over Fingrid's 10,767 km, from ESA's published plans.
- Simulated and marked so on screen: each span's criticality, the paid ICEYE order, the satellite IoT alert and prices.

## EU space technologies

- Copernicus Sentinel-1 (every pass, 10 m, through cloud and darkness) and Sentinel-2 (every clear scene).
- ESA's published Sentinel-1 acquisition plans: each span's next free look, in hours.
- Copernicus Climate Change Service ERA5-Land: the ground state of each radar pass (frozen, wet snow, thawed).
- ICEYE, a Copernicus Contributing Mission: the paid image a person may order for what stays unexplained (a mock adapter in the demo).
- Kinéis satellite IoT: a short alert when the box is isolated (simulated).
- Next: Galileo OSNMA for an authenticated field position, EGMS for tower movement, and Finland's national laser scan (98% of the grid already scanned at 5 points per m², 20 from 2026) as the baseline for objects of 2 × 2 × 1 m.

## Challenge

Challenge #1, Cybersecurity for space-based strategic enablers (Resilient Finland). GridGuard keeps critical-infrastructure awareness working through network outages and hybrid activity that hides behind ordinary causes: the box runs isolated, a check that cannot run never reads as a pass, a manipulated register entry never explains a change, and every decision is chained in a tamper-evident log. The tower number is the primary location, so GNSS jamming does not misplace a crew.

## Team

Petri Korhonen: project lead and the satellite engine. Janne Piiroinen: control room and field app. Timo Oiva: product and security. Sami Malmi: strategy and pitch.

## Links

- Live demo: https://gridguard.sunrisesoftware.app
- Video: https://youtu.be/jKtVassZJxI
- Code: https://github.com/JannePiiroinen/GridGuard

Contains modified Copernicus Sentinel data 2026. © Maanmittauslaitos (National Land Survey of Finland), CC BY 4.0. © OpenStreetMap contributors.
```

## Where each number comes from

Every number above is in the README's "What was measured", with how it was measured; the 98% laser coverage was
measured on 28.11.2026 from the National Land Survey's published scan records against Fingrid's lines as
OpenStreetMap tags them (exploration, outside the product).
