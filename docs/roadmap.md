# GridGuard: roadmap

Gates only. The team's items are on the Atlas timeline of `cassini-2026`, the code tasks in
[`BACKLOG.md`](BACKLOG.md), the state in [`BUILD_INFO.json`](BUILD_INFO.json). A gate is falsifying:
it says what blocks, never "approved". Updated **28.11.2026**.

Times are Helsinki time. Petri confirmed on 26.11.2026 that code starts Fri 17:00. Sunday as the organiser's page states (decision T30): the submission deadline is 14:00 Helsinki.

| When | Gate | Blocks if |
|---|---|---|
| Fri 27.11. 17:00 | Code may start | anything was committed before it |
| Fri 27.11. 18:00 | The data model is fixed and in `db/`; Compose starts on both machines | either machine cannot start the database |
| Fri 27.11. 22:00 | The map shows the demo section's lines and spans; the Sentinel-2 summer change and the Sentinel-1 monthly mosaics are fetched (T17, P3) | there is no data from the demo area |
| Sat 28.11. 13:00 | **The first full chain on real data:** a span's change becomes an event with a state on the map. The radar per overpass (T40) is built beside the gate, not after it; after the gate: the crisis moment on the isolated machine and the Galileo OSNMA check on a recording (T31) | the chain breaks anywhere |
| Sat 28.11. 20:00 | **The demo path is complete,** and the hands-on demo shows all three users (decision T36): the engine's events, the control room view with the before and after images, the field engineer's phone view; screen-capture clips to Timo and Sami | a step of the demo path is missing, or one of the three users cannot be tried |
| Sun 29.11. 10:00 | The numbers to the pitch side (T32): the explanation rate as two numbers (all open data, and without the grid company's own project), detection share against confirmed harvests as a range with its sample size, false alarms per 100 km a year (decision T38), the cost calculator's result, each from the weekend's code | a number has no measured run behind it |
| Sun 29.11. 12:00 | **Code freeze** | |
| Sun 29.11. 14:00 | Submission to Taikai and CASSINI's form | |
| Sun 29.11. 14:45 | Pitches | |
| Wed 2.12. | EU demo day | |
