# GridGuard LESSONS

Newest first. The **root cause** is the heading, not the symptom, because the root cause repeats
elsewhere. Only lessons whose price was actually paid in this entry. A lesson that becomes a
permanent rule moves into `CLAUDE.md`; the rules carried over from the earlier hackathons are already
there.

## The weekend was built for the operator and measured for the jury, but nothing was built to be seen on stage (29.11.2026)

GridGuard's weekend went to what the operator needs and what can be measured: the funnel on every free pass,
explainers that must fit, numbers with how they were measured, isolated operation. The stage got the control room
as it is, a careful two-minute tour of flat maps and lists. Another team's stage demo showed a three-dimensional map
of aerial photo and laser scanning, and its business story was worked far further; on stage that view sold better
than our measured numbers. The view was within reach: the National Land Survey's open 0.5 m orthophoto and open
0.5 points/m² laser scan make such a scene in about a day, and GridGuard's own pitch already said the laser baseline
was the next step. For the operator the 3D view adds little; for the jury's first thirty seconds it is what they
remember. **Rule:** in a hackathon, build one view for the stage early, from open data, that a judge understands
without words (for GridGuard: a finding in 3D, the corridor's laser points and the aerial photo together), and tell
the measured numbers on top of it; the business story is worked from Friday evening, not on Sunday morning.

## An origin that names no cache lets the CDN choose hours (28.11.2026)

The hosted demo's web files went out without a Cache-Control header. Cloudflare then kept `autodemo.js` and `config.js`
at its edge (a HIT 45 minutes old) and told browsers to keep them four hours. After the redeploy of PR 66 the server
answered with the new autodemo and `#66`, while the public address still served the old script and showed `#62`.
The origin's `no-cache` alone stopped the edge (it then revalidated every request) but not the browsers: the zone's
Browser Cache TTL still rewrote the header to `max-age=14400`. A Cloudflare cache rule for the demo's host, every
path but `/api/`, with the browser TTL set to respect the origin, passed `no-cache` through (checked 28.11. about
16:40; the API stays dynamic). **Rule:** the hosted proxy sends `Cache-Control: no-cache` for the control room's
files (an ETag makes the check cheap), the CDN is set to pass it to browsers, and after a redeploy the public address
is checked, not only the server: the version in `config.js`, one string of the changed file and the
`cache-control` a browser receives.

## A name looked up before it existed stays missing for the resolver's negative time (28.11.2026)

Before the hosted demo's route was added in Cloudflare, the session checked the new name with curl. The venue's resolver
cached the "no such name" for the zone's negative time (30 minutes); once the route and its DNS record existed, Cloudflare's
and Google's resolvers answered at once, but the venue's network and Petri's Chrome still could not open the page.
**Rule:** never look up a public name before its record exists; check a new name against a public resolver
(`dig @1.1.1.1`) and the service with `curl --resolve`, and tell the person how long a local "not found" can last.

## A file's download name came from its title, and the title had no extension (28.11.2026)

The autodemo video went to Atlas with a descriptive title; Atlas served the download under that title, cut short and
without `.mp4`, and QuickTime would not open it although the file was a sound MP4. **Rule:** a file uploaded for people
to open has a title that ends in its own extension (`GridGuard-autodemo-v61.mp4`); read the download's name
(`Content-Disposition`) before announcing it.

## A rate said without the period it was measured over gets multiplied wrong (28.11.2026)

The unexplained residuals went into the changelog, the status and the thread as "11.8 per 100 km a month",
although the engine compares one summer with the next: the figure was the yearly count divided by twelve. In the
morning the number had to be untangled before it could go towards the pitch: whether it repeats after every
satellite pass (it does not), and what it means for the whole grid, where a quick multiplication came out an
order of magnitude off. **Rule:** a rate carries the comparison it was measured on (here one summer pair a year)
and is never converted to a shorter period the engine did not measure; a figure scaled to the whole grid is said
as arithmetic from one line, with the line's length.

## A status written from memory missed what the partner had already delivered (27.11.2026)

The evening's Atlas timeline and both status documents still listed Janne's machine details and his
Copernicus account as awaited, although he had acknowledged both in the thread at noon; the workspace's
own notes (`huomiot`, `odotus-kuitattu`) said so. Corrected in timeline version 10 within the hour.
**Rule:** before rewriting the timeline or a status document, read `atlas_get_workspace` and act on its
`huomiot` and decision records first; never carry a wait forward from memory.

## A squash-merged base turns a stacked branch's shared files into add/add conflicts (27.11.2026)

`petri/sentinel-layers` was stacked on `petri/grid-ingest`; after the base was squash-merged, merging
`origin/main` into the stacked branch conflicted in every file the base had added, because main's
squash commit has no common history with the base's commits. Fixed by merging the final base branch
(clean) and then recording main with `git merge -s ours`, after checking that main's tree was identical
to the base's. **Rule:** avoid stacking; when a base is squash-merged, merge the base branch itself into
the stacked branch, and use `-s ours` for main only when `git rev-parse origin/main^{tree}` equals the
base's tree.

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
