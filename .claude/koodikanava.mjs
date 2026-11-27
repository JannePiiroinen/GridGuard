#!/usr/bin/env node
// The code channel's client (session 199, adr.atlas.173): short technical status lines between two
// members' Claude Code sessions, through Atlas's /koodikanava route. Node 18 or newer, no dependencies.
// Canonical copy: in the team's Atlas repository; a project copies it to .claude/koodikanava.mjs
// beside koodikanava.json.
//
//   node .claude/koodikanava.mjs say --tila <working|blocked|needs-review|done|handoff|question> [--pr N] "text"
//   node .claude/koodikanava.mjs read [--raja N]
//   node .claude/koodikanava.mjs hook <session-start|prompt|tool|stop>      (from .claude/settings.json)
//
// The key is ATLAS_KOODIKANAVA_TOKEN (the member's own KOODIKANAVA_TOKEN_<identity> value) and the
// channel's address is ATLAS_KOODIKANAVA_URL. Both come from the environment of each machine only: this
// copy lives in a project's repository, and no address or key is written into one. A hook never blocks
// Claude Code: it always exits 0, and when the channel cannot be reached it says why in one line, because
// a silent channel would read as "nothing new".
import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

export const TILAT = ['working', 'blocked', 'needs-review', 'done', 'handoff', 'question'];
/** How often a long turn looks for the other member's lines between tool calls. */
export const TYOKALU_VALI_MS = 120_000;
/** How often an unreachable channel is said again on a prompt. */
export const VIRHE_VALI_MS = 600_000;
const AIKARAJA_MS = 4_000;

const kansio = dirname(fileURLToPath(import.meta.url));

function asetukset() {
  const tiedosto = join(kansio, 'koodikanava.json');
  let a = {};
  if (existsSync(tiedosto)) {
    try {
      a = JSON.parse(readFileSync(tiedosto, 'utf8'));
    } catch {
      a = {};
    }
  }
  return {
    url: process.env.ATLAS_KOODIKANAVA_URL || null,
    kanava: process.env.ATLAS_KOODIKANAVA_KANAVA || a.kanava || null,
    avain: process.env.ATLAS_KOODIKANAVA_TOKEN || null,
    tila: process.env.ATLAS_KOODIKANAVA_TILA || join(kansio, 'koodikanava.local.json'),
  };
}

function lueTila(polku) {
  try {
    return JSON.parse(readFileSync(polku, 'utf8'));
  } catch {
    return { istunnot: {}, viimeisin: null, viimeGit: null };
  }
}

function kirjoitaTila(polku, t) {
  try {
    writeFileSync(polku, JSON.stringify(t, null, 2));
  } catch {
    // A state file that cannot be written repeats lines; it never stops a hook.
  }
}

/** One call to the channel: { ok, status, body } or { ok: false, syy } with the cause in words. */
export async function kutsu(a, metodi, kysely, body) {
  if (!a.avain) return { ok: false, syy: 'ATLAS_KOODIKANAVA_TOKEN is not set in this environment (restart Claude Code after setting it)' };
  if (!a.url) return { ok: false, syy: 'ATLAS_KOODIKANAVA_URL is not set in this environment (the channel\'s address; restart Claude Code after setting it)' };
  if (!a.kanava) return { ok: false, syy: 'no channel: set kanava in .claude/koodikanava.json or ATLAS_KOODIKANAVA_KANAVA' };
  let url;
  try {
    url = new URL(a.url);
  } catch {
    return { ok: false, syy: 'ATLAS_KOODIKANAVA_URL is not a valid address' };
  }
  for (const [k, v] of Object.entries(kysely ?? {})) if (v !== null && v !== undefined) url.searchParams.set(k, String(v));
  try {
    const r = await fetch(url, {
      method: metodi,
      headers: { Authorization: `Bearer ${a.avain}`, 'content-type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(AIKARAJA_MS),
    });
    let b = null;
    try {
      b = await r.json();
    } catch {
      b = null;
    }
    if (!r.ok || !b || b.ok !== true) return { ok: false, syy: `HTTP ${r.status}: ${b && b.error ? b.error : 'no readable answer'}` };
    return { ok: true, status: r.status, body: b };
  } catch (e) {
    return { ok: false, syy: `unreachable (${e && e.name === 'TimeoutError' ? `no answer in ${AIKARAJA_MS / 1000} s` : e instanceof Error ? e.message : String(e)})` };
  }
}

const kello = new Intl.DateTimeFormat('en-GB', { timeZone: 'Europe/Helsinki', hour: '2-digit', minute: '2-digit' });
const paiva = new Intl.DateTimeFormat('en-GB', { timeZone: 'Europe/Helsinki', day: 'numeric', month: 'numeric' });

/** One line as a session reads it. */
export function muotoile(r, nyt = Date.now()) {
  const t = new Date(r.luotu);
  const aika = nyt - t.getTime() > 20 * 3600_000 ? `${paiva.format(t)} ${kello.format(t)}` : kello.format(t);
  const osat = [`#${r.n}`, aika, r.identiteetti, r.laji === 'git' ? '[git]' : `[${r.tila}]`];
  if (r.haara) osat.push(r.haara);
  if (r.pr) osat.push(`PR ${r.pr}`);
  if (r.commit) osat.push(`@${r.commit.slice(0, 7)}`);
  return `${osat.join(' ')}: ${r.teksti}`;
}

/** Whether a line is this very session's own (the other session of the same person is not). */
export function oma(r, mina, istunto) {
  return r.identiteetti === mina && istunto !== null && r.istunto === istunto;
}

function git(args) {
  try {
    return execFileSync('git', args, { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], timeout: 5_000 }).trim();
  } catch {
    return null;
  }
}

/** The repository's facts as one line: branch, head, changed files, ahead and behind, and the pull request with its checks when gh can say. */
export function gitTila() {
  const haara = git(['rev-parse', '--abbrev-ref', 'HEAD']);
  if (haara === null) return null;
  const commit = git(['rev-parse', '--short=7', 'HEAD']);
  const muutetut = (git(['status', '--porcelain']) ?? '').split('\n').filter(Boolean).length;
  const osat = [`${muutetut} changed`];
  const ero = git(['rev-list', '--left-right', '--count', '@{u}...HEAD']);
  if (ero) {
    const [taakse, eteen] = ero.split(/\s+/).map(Number);
    if (eteen) osat.push(`ahead ${eteen}`);
    if (taakse) osat.push(`behind ${taakse}`);
  } else osat.push('no upstream');
  let pr = null;
  try {
    const p = JSON.parse(execFileSync('gh', ['pr', 'view', '--json', 'number,state,statusCheckRollup'], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], timeout: 8_000 }));
    pr = p.number;
    const tulos = (c) => String(c.conclusion || c.state || c.status || '').toUpperCase();
    const checks = p.statusCheckRollup ?? [];
    const ok = checks.filter((c) => ['SUCCESS', 'NEUTRAL', 'SKIPPED'].includes(tulos(c))).length;
    const punaiset = checks.filter((c) => ['FAILURE', 'ERROR', 'CANCELLED', 'TIMED_OUT', 'ACTION_REQUIRED'].includes(tulos(c))).length;
    const kesken = checks.length - ok - punaiset;
    osat.push(`PR ${p.number} ${String(p.state).toLowerCase()}, checks ${ok} ok${punaiset ? ` ${punaiset} failed` : ''}${kesken ? ` ${kesken} pending` : ''}`);
  } catch {
    // No gh, no login, or no pull request for this branch: the line says only what git says.
  }
  return { haara, commit, pr, teksti: osat.join(', ') };
}

async function lueStdin() {
  if (process.stdin.isTTY) return {};
  let s = '';
  for await (const c of process.stdin) s += c;
  try {
    return JSON.parse(s || '{}');
  } catch {
    return {};
  }
}

/** The new lines this session has not seen, as text, and the state advanced; or the cause it could not read. */
export async function uudet(a, t, istunto) {
  const i = (t.istunnot[istunto ?? '-'] ??= { nahty: null, tarkistettu: 0, virheSanottu: 0 });
  const v = await kutsu(a, 'GET', { kanava: a.kanava, jalkeen: i.nahty ?? undefined, raja: i.nahty === null ? 10 : 50 });
  if (!v.ok) return { ok: false, syy: v.syy, i };
  const rivit = v.body.rivit.filter((r) => !oma(r, v.body.identiteetti, istunto));
  i.nahty = v.body.uusin ?? i.nahty;
  return { ok: true, rivit, identiteetti: v.body.identiteetti, taynna: v.body.taynna, i };
}

async function hook(laji) {
  const a = asetukset();
  const syote = await lueStdin();
  const istunto = typeof syote.session_id === 'string' ? syote.session_id.slice(0, 64) : null;
  const t = lueTila(a.tila);
  if (istunto) t.viimeisin = istunto;
  const nyt = Date.now();

  if (laji === 'session-start') {
    const v = await kutsu(a, 'GET', { kanava: a.kanava, raja: 8 });
    if (!v.ok) {
      console.log(`[code channel ${a.kanava ?? '?'}] NOT AVAILABLE: ${v.syy}. Status lines will not reach the other member until this is fixed.`);
    } else {
      const i = (t.istunnot[istunto ?? '-'] ??= { nahty: null, tarkistettu: 0, virheSanottu: 0 });
      i.nahty = v.body.uusin;
      i.tarkistettu = nyt;
      const rivit = v.body.rivit;
      console.log(`[code channel ${a.kanava}] ok, you are ${v.body.identiteetti}. ${rivit.length ? `Last ${rivit.length}:` : 'No lines yet.'}`);
      for (const r of rivit) console.log(`  ${muotoile(r, nyt)}`);
      console.log('After each change or request, post one status line: node .claude/koodikanava.mjs say --tila <state> [--pr N] "short English text". Read more: node .claude/koodikanava.mjs read');
    }
  } else if (laji === 'prompt' || laji === 'tool') {
    const i0 = t.istunnot[istunto ?? '-'];
    if (laji === 'tool' && i0 && nyt - (i0.tarkistettu ?? 0) < TYOKALU_VALI_MS) return kirjoitaTila(a.tila, t);
    const u = await uudet(a, t, istunto);
    u.i.tarkistettu = nyt;
    let teksti = '';
    if (!u.ok) {
      if (laji === 'prompt' && nyt - (u.i.virheSanottu ?? 0) > VIRHE_VALI_MS) {
        teksti = `[code channel] NOT AVAILABLE: ${u.syy}`;
        u.i.virheSanottu = nyt;
      }
    } else if (u.rivit.length) {
      teksti = [`[code channel] ${u.rivit.length} new line(s) from the other member${u.taynna ? ' (more waiting: node .claude/koodikanava.mjs read)' : ''}:`, ...u.rivit.map((r) => `  ${muotoile(r, nyt)}`)].join('\n');
    }
    if (teksti) {
      if (laji === 'prompt') console.log(teksti);
      else console.log(JSON.stringify({ hookSpecificOutput: { hookEventName: 'PostToolUse', additionalContext: teksti } }));
    }
  } else if (laji === 'stop') {
    const g = gitTila();
    if (g && g.teksti && `${g.haara}|${g.commit}|${g.teksti}` !== t.viimeGit) {
      const v = await kutsu(a, 'POST', null, { kanava: a.kanava, laji: 'git', teksti: g.teksti, haara: g.haara, pr: g.pr ?? undefined, commit: g.commit ?? undefined, istunto: istunto ?? undefined });
      if (v.ok) t.viimeGit = `${g.haara}|${g.commit}|${g.teksti}`;
    }
  }
  kirjoitaTila(a.tila, t);
}

function arvo(args, nimi) {
  const i = args.indexOf(nimi);
  if (i === -1) return null;
  const v = args[i + 1];
  args.splice(i, 2);
  return v ?? null;
}

async function say(args) {
  const a = asetukset();
  const tila = arvo(args, '--tila');
  const pr = arvo(args, '--pr');
  const teksti = args.join(' ').trim();
  if (!tila || !TILAT.includes(tila)) throw new Error(`--tila must be one of ${TILAT.join(', ')}`);
  if (!teksti) throw new Error('give the line: say --tila <state> [--pr N] "short English text"');
  if (pr !== null && !/^\d+$/.test(pr)) throw new Error('--pr must be a pull request number');
  const t = lueTila(a.tila);
  const haara = git(['rev-parse', '--abbrev-ref', 'HEAD']);
  const commit = git(['rev-parse', '--short=7', 'HEAD']);
  const v = await kutsu(a, 'POST', null, { kanava: a.kanava, laji: 'tila', tila, teksti, haara: haara ?? undefined, pr: pr ? Number(pr) : undefined, commit: commit ?? undefined, istunto: t.viimeisin ?? undefined });
  if (!v.ok) throw new Error(`not posted: ${v.syy}`);
  console.log(`posted ${muotoile(v.body.rivi)}`);
}

async function read(args) {
  const a = asetukset();
  const raja = arvo(args, '--raja') ?? '20';
  const v = await kutsu(a, 'GET', { kanava: a.kanava, raja });
  if (!v.ok) throw new Error(v.syy);
  console.log(`[code channel ${a.kanava}] you are ${v.body.identiteetti}; last ${v.body.rivit.length}:`);
  for (const r of v.body.rivit) console.log(`  ${muotoile(r)}`);
}

/** Run as a program, not imported by a test. Windows paths compare without case. */
const sama = (x, y) => (process.platform === 'win32' ? x.toLowerCase() === y.toLowerCase() : x === y);
const suoraan = Boolean(process.argv[1]) && sama(resolve(fileURLToPath(import.meta.url)), resolve(process.argv[1]));
if (suoraan) {
  const [komento, ...args] = process.argv.slice(2);
  try {
    if (komento === 'hook') {
      await hook(args[0]).catch(() => undefined);
      process.exitCode = 0;
    } else if (komento === 'say') await say(args);
    else if (komento === 'read') await read(args);
    else throw new Error('usage: koodikanava.mjs say --tila <state> [--pr N] "text" | read [--raja N] | hook <session-start|prompt|tool|stop>');
  } catch (e) {
    console.error(e instanceof Error ? e.message : String(e));
    process.exitCode = komento === 'hook' ? 0 : 1;
  }
}
