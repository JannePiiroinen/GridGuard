# GridGuard: UI design

How the service looks and what each view shows. Written at the event from the mockups Janne made
before it (a design canvas outside this repository, 25.11.2026); no markup from the mockups is copied,
the views are built from this text. The data each view shows comes from the contract in
[`architecture.md`](architecture.md); where the mockups and the contract differ, the contract wins and
the difference is listed at the end.

## Look

Light, in the spirit of Fingrid's own public visual language (read from fingrid.fi's stylesheet on
27.11.2026), so the grid operator's people recognise it as a tool of their own world: white panels
on a pale blue-grey ground, slate text, Fingrid red for the one thing that asks for action, teal as
the second colour, 10 px corners and Inter. GridGuard keeps its own name and mark: no Fingrid logo
or name is used as the product's brand, since that would read as made or endorsed by Fingrid.

| Token | Value | Use |
|---|---|---|
| `--bg` | `#F3F6F8` | Page ground |
| `--bar`, `--panel` | `#FFFFFF` | Top bar, side panel, cards, popups |
| `--panel-2` | `#EAEEF1` | Chips, bars inside panels |
| `--line` | `#D5DDE3` | Borders and dividers |
| `--text` | `#3D5560` | Text; the span line on the map |
| `--muted` | `#5D717B` | Labels, secondary text (4.5:1 on the ground) |
| `--unexplained` | `#D4121E` | Unexplained change: the one thing that asks for action |
| `--explained` | `#009996` | Explained change on the map; `#007A78` where teal is text |
| `--unchecked` | `#5D717B` | Unchecked: the check could not run (dashed line) |
| `--none` | `#AEBAC2` | No event on the span |
| `--ok` | `#1E8A4C` | Online, synced |
| `--sim` | `#B0101A` | The simulated marking (dashed outline) |

Red and teal differ in lightness as well as hue, and unchecked is dashed, so the states read without
colour too. Type: Inter (SIL OFL), bold headings, tabular figures for ids and numbers. The fonts are
served from the web image, never from a CDN or Fingrid's site, so the isolated box looks the same.
The base map is CARTO's light Positron style; isolated, a plain pale ground.

## Views

### 1. Operator map (the morning list)

- **Top bar:** GridGuard, the line (`L-1896`, km, spans), the data age (hours since the newest
  observation ended, computed), the readiness level, the online or isolated state, and a dashed
  **SIMULATED** badge whenever any row on screen is simulated.
- **Side panel:**
  - *This pass*, the funnel: spans, spans with an event, explained, unexplained, unchecked.
  - *Hybrid queue* and *Maintenance queue*, each ordered as the API returns it. A card shows the
    span, the reason (no explainer; or why the explanation was rejected), the data age, the
    recommended action (`wait_free`, `image`, `visit`) and its price.
  - The sentence "An empty queue means nothing we could see", with the number of unchecked spans.
- **Map:** the spans coloured by the state of their latest event; spans with no event in `--none`.
  Hover shows the span; a click on a queue card or an event span opens the event.
- **Legend:** the three states and "no event", each with its count.

### 2. Event reasoning (inspection request)

- Before and after (decision T36): when the engine has stored an image pair, the two images lie on
  two maps one over the other; the person drags a line across them (mouse, touch, or the arrow keys)
  to compare. Both maps move together. The observed change, the span and its corridor are drawn on
  both. The pixels are shown as they are (nearest neighbour), not smoothed; the source, the period
  and the attribution are under the images, and a simulated pair is marked.

- The span on a small map with its corridor, reference strip and the observed change.
- What was measured: the layer, the source, the magnitude, the area, the data age.
- Why it is (or is not) in a queue: each explainer considered, and for a rejected one the reason
  (`wider_than_declared`, `before_declaration`, `different_kind`).
- p and score, the readiness level they were computed under.
- The options with their price and delay: wait for the free look (until when), order an image,
  send a crew. Buttons for `POST /events/{id}/action`.
- The request text for the crew is composed from a fixed template and the event's fields; no
  language model writes it.
- At the bottom: the ledger head that covers the event.
- Continuous monitoring (decision T40): when the change was first seen, the latest free pass, how many
  passes agree, the next free pass and when its result is known; every source's latest word on the
  span. "Nothing there" dismisses a finding with a required reason and is counted as a false alarm
  (T38); the drone is shown as a concept.
- The decision: the person writes their name (and why, if they want), then picks wait for the free
  look, order the image, add to a planned route or send a crew now. The latest decision shows on top
  with its ledger number; earlier ones stay listed. A dispatch or a route puts the task on the phone.

### 3. Field task (phone, offline)

- An offline banner when there is no network; reports are kept on the phone and sync later.
- The task: span, towers, the change in one sentence from the template, a small map.
- Position: the tower number first; GNSS or Galileo with its accuracy beside it, marked simulated
  where a browser cannot know the constellation (architecture.md, still open).
- Three answers: `confirmed`, `rejected` (no change found), `no_access`; a note. Each report carries a
  phone-made `client_id`, so a sync never stores it twice.

### 4. Field sync

- After the network returns: each report with its device time and server time.
- Two crews' different answers on one event are both kept and shown side by side.
- The Kinéis alert: its 16 bytes and state (`queued`, `sent`), simulated until the kit works.

## Where the mockups differ from the contract

| Mockup | Contract and decisions | Built as |
|---|---|---|
| Five span states (no change, not observed, not interpretable, explained, unexplained) | Three event states: `explained`, `unexplained`, `unchecked` | Three states plus "no event" |
| One queue Q1-Q3 | Two queues: `maintenance` and `hybrid` | Two queues |
| "Text drafted by AI" | No language model in the decision path | Template text |
| Radar dB series as the evidence | Sentinel-2 summer change first (P3) | The observation's own layer and source |
| No readiness level, no prices | Readiness level (T12), the cost per option, wait for the free look (P5) | In the bar and in the reasoning |
| "Synthetic demo data" | `simulated` on every row | "SIMULATED", per row and in the bar |
