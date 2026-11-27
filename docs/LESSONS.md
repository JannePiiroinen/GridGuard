# GridGuard LESSONS

Newest first. The **root cause** is the heading, not the symptom, because the root cause repeats
elsewhere. Only lessons whose price was actually paid in this entry. A lesson that becomes a
permanent rule moves into `CLAUDE.md`; the rules carried over from the earlier hackathons are already
there.

## A rebase after the push rewrites history someone may already hold (27.11.2026)

`petri/grid-ingest` was pushed and had a pull request; to put it on top of the newly merged Compose
skeleton it was rebased and pushed with `--force-with-lease`, which `CLAUDE.md` forbids because the
history is the evidence of what was built at the event. Nothing was lost, but the branch's first
pushed commits no longer exist on GitHub. **Rule:** rebase only a branch that has never been pushed;
once it is on GitHub, take `origin/main` in with `git merge origin/main` and push normally.

## A login that keeps no refresh token cannot run unattended (26.11.2026)

The first openEO coherence run used the device-code login, which stored no refresh token; the job
script waited for a browser approval nobody gave and timed out after 300 seconds, and Petri had to
approve twice. Fixed with `authenticate_oidc(max_poll_time=900, store_refresh_token=True)`.
**Rule:** before a job is left to run alone, log in once with the refresh token stored and test a
login that needs no browser.

## A secret pasted by a person is checked by its shape, never by printing it (26.11.2026)

The CDSE client secret went into `.env` twice in a row, so the value was 172 characters instead of
86. It was found from the length and fixed by keeping the first half, then confirmed with one token
request (HTTP 200), without the value ever reaching the screen. **Rule:** after a person types a key
into `.env`, check its length and character class and make one test call; never echo it.

## Non-ASCII text edited with a tool that does not know its encoding (26.11.2026)

A Perl one-liner without `use utf8` double-encoded the Finnish letters in the plan PDF's HTML, and the
strings had to be repaired one by one. **Rule:** edit text with Finnish letters in Python (UTF-8) or
with the editor, not with `perl -pe` or `sed` on multi-byte patterns.

## Sentinel Hub bills every product a request touches (27.11.2026)

A per-tile request over several years of Sentinel-1 GRD billed the overlapping products of 2018-2021
separately; about 31 PU went before it was noticed. One request per acquisition date bills once per
pass. **Rule:** fetch Sentinel-1 GRD per acquisition date (or per relative orbit with ORBIT
mosaicking), and log the `x-processingunits-spent` header of every request.
