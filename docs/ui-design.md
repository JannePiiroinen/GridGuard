# GridGuard: UI design

How the service looks and what each view shows. Written at the event from the mockups Janne made
before it (a design canvas outside this repository, 25.11.2026); no markup from the mockups is copied,
the views are built from this text. The data each view shows comes from the contract in
[`architecture.md`](architecture.md); where the mockups and the contract differ, the contract wins and
the difference is listed at the end.

## Look

Dark first: the operator works in a control room and the field crew in a forest at night.

| Token | Value | Use |
|---|---|---|
| `--bg` | `#0E151B` | Page ground |
| `--bar` | `#0A1015` | Top bar |
| `--panel` | `#16212A` | Side panel, cards, popups |
| `--panel-2` | `#24313D` | Chips, bars inside panels |
| `--line` | `#26343F` | Borders and dividers |
| `--text` | `#E6ECEF` | Text |
| `--muted` | `#9AA8B3` | Labels, secondary text (passes 4.5:1 on `--panel`) |
| `--unexplained` | `#F08A4B` | Unexplained change: the one thing that asks for action |
| `--explained` | `#6E9BE0` | Explained change |
| `--unchecked` | `#B39BE0` | Unchecked: the check could not run (dashed line) |
| `--none` | `#6F7C77` | No event on the span |
| `--ok` | `#5FC08A` | Online, synced |
| `--sim` | `#F8B892` | The simulated marking (dashed outline) |

Orange and blue differ in lightness as well as hue, and unchecked is dashed, so the states read
without colour too. Type: IBM Plex Sans for text, IBM Plex Mono for ids, numbers and hashes. The
fonts are served from the web image, never from a CDN, so the isolated box looks the same.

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
- Not yet: the action buttons. `POST /events/{id}/action` needs a place to store the action and a
  ledger kind for it, a contract change agreed with Petri first.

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
