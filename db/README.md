# db: the data contract in code

The schema of `docs/architecture.md` (decision T35) as plain SQL migrations, applied in file-name order.

| Path | What | Who |
|---|---|---|
| `migrations/001_schema.sql` | Tables, checks and indexes | Petri |
| `migrations/002_ledger.sql` | The tamper-evident chain: `ledger_append`, `ledger_verify`, the triggers | Petri |
| `migrations/003_event_image.sql` | An event's before and after images for the control room (T36) | Petri |
| `migrations/004_action.sql` | The control room's actions, append-only and chained (T36) | Janne |
| `migrations/005_continuous.sql` | Continuous monitoring: an event's per-pass fields, a dismissal with a reason, the image kinds (T40) | Petri |
| `migrations/006_image_order.sql` | ICEYE orders through the mock adapter (P-18) | Janne |
| `migrations/007_engine_run.sql` | The engine's run log: which code wrote the data, and when (T46) | Petri |
| `migrations/008_known_site.sql` | "No action: known site" (`accept`, T56) and the simulated experimental image kind `superres_sim` (T58) | Petri |
| `seed/` | Seed rows for the UI before the engine has run | Janne |
| `tests/` | Database tests | both |
| `test.sh` | Applies the migrations to a throwaway container and runs the tests | both |

## Using it

- **Compose:** mount `db/migrations` as `/docker-entrypoint-initdb.d` in the database container. The
  image runs the files once, in order, on an empty data volume; after a schema change, remove the
  volume to start over.
- **A new migration on an existing database:** apply the one file instead of starting over, for example
  `docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < db/migrations/007_engine_run.sql`
  (add `-p <project>` after `docker compose` for a stack started under another project name). Each file can run
  once; 007 can run again; 008 once.
- **Tests:** `db/test.sh` (Docker needed). `DB_TEST_IMAGE` selects the image; the default is the
  multi-arch `imresamu/postgis:17-3.6`. The tests should also pass on the Compose image.

## The ledger

- Every insert, update and delete on `event`, `field_report`, `readiness` and `outbound` is appended to
  `ledger` automatically by a trigger, as `{"op": ..., "row": ...}`. Neither the engine nor the API
  computes a hash or calls `ledger_append` for these tables.
- `ledger` is append-only: update, delete and truncate are refused.
- `SELECT * FROM ledger_verify()` returns `checked`, `first_bad_seq` (NULL when intact) and `head` (the
  last hash). `GET /log/verify` returns it; `GET /health` shows the start of `head`.
- The hash covers the sequence number, kind, row id, the time in UTC and the payload, so verification
  gives the same answer in any session time zone.

## Rules the schema enforces

- English enum values only; `simulated` on every data table, and `span.criticality_simulated` for the
  operator's simulated criticality on a real span.
- An `explained` event names its explainer, and an event with a rejected explanation is never
  `explained` (decision P4).
- A field report is stored once per `client_id` (`INSERT ... ON CONFLICT (client_id) DO NOTHING` for an
  offline sync).
- An outbound alert is at most 16 bytes, and a sent alert has its sending time.
