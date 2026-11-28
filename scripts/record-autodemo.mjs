#!/usr/bin/env node
// Records the control room's autodemo (decision T47) as an MP4, for the stage demo's recorded fallback and
// the hosted page. Chrome runs headless at 1920 x 1080; the script waits for the map, presses Play, takes the
// screen as Chrome paints it (DevTools screencast) until the last step has had its time, and ffmpeg turns the
// frames into a constant 30 fps H.264 video.
//
//   node scripts/record-autodemo.mjs [--url http://localhost:8080/] [--out data/raw/video/gridguard-autodemo.mp4]
//
// Needs Google Chrome and ffmpeg. Nothing is written to the stack: the autodemo is read-only.
import { spawn, execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";

const arg = (name, fallback) => {
  const i = process.argv.indexOf(`--${name}`);
  return i > 0 ? process.argv[i + 1] : fallback;
};
const URL_ = arg("url", "http://localhost:8080/");
const OUT = resolve(arg("out", "data/raw/video/gridguard-autodemo.mp4"));
const WIDTH = Number(arg("width", 1920)), HEIGHT = Number(arg("height", 1080));
const PORT = 9333;
const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const MAX_S = 240;  // never record longer than this, whatever the page does

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const work = mkdtempSync(join(tmpdir(), "gg-record-"));
const profile = join(work, "profile");
const frames = join(work, "frames");
mkdirSync(frames);

const chrome = spawn(CHROME, [
  "--headless=new", `--remote-debugging-port=${PORT}`, `--user-data-dir=${profile}`,
  `--window-size=${WIDTH},${HEIGHT}`, "--hide-scrollbars", "--force-device-scale-factor=1",
  "--no-first-run", "--no-default-browser-check", "--enable-unsafe-swiftshader", "about:blank",
], { stdio: "ignore" });

let ws, nextId = 1;
const pending = new Map();
const handlers = [];
function send(method, params = {}) {
  const id = nextId++;
  ws.send(JSON.stringify({ id, method, params }));
  return new Promise((resolve, reject) => pending.set(id, { resolve, reject }));
}
async function evaluate(expression) {
  const r = await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
  return r.result && r.result.value;
}

async function main() {
  let target;
  for (let i = 0; i < 50 && !target; i++) {
    await sleep(200);
    try {
      const list = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
      target = list.find((t) => t.type === "page");
    } catch {}
  }
  if (!target) throw new Error("Chrome did not open its debugging port");
  ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((r, j) => { ws.onopen = r; ws.onerror = j; });
  ws.onmessage = (m) => {
    const msg = JSON.parse(m.data);
    if (msg.id && pending.has(msg.id)) {
      const p = pending.get(msg.id);
      pending.delete(msg.id);
      msg.error ? p.reject(new Error(msg.error.message)) : p.resolve(msg.result);
    } else if (msg.method) handlers.forEach((h) => h(msg));
  };

  await send("Page.enable");
  await send("Runtime.enable");
  await send("Emulation.setDeviceMetricsOverride", { width: WIDTH, height: HEIGHT, deviceScaleFactor: 1, mobile: false });
  await send("Page.navigate", { url: URL_ });

  // Wait for the span layers on the map (the autodemo needs them), then a moment for the base map's tiles.
  let ready = false;
  for (let i = 0; i < 300 && !ready; i++) {
    await sleep(200);
    ready = await evaluate("!!(window.gridguardMap && window.gridguardMap.getLayer('spans'))").catch(() => false);
  }
  if (!ready) throw new Error("the control room's map did not load");
  await sleep(2500);

  const shots = [];
  handlers.push((msg) => {
    if (msg.method !== "Page.screencastFrame") return;
    const { data, metadata, sessionId } = msg.params;
    shots.push({ t: metadata.timestamp, data });
    send("Page.screencastFrameAck", { sessionId }).catch(() => {});
  });
  await send("Page.startScreencast", { format: "jpeg", quality: 92, maxWidth: WIDTH, maxHeight: HEIGHT, everyNthFrame: 1 });
  await sleep(1500);
  await evaluate("document.getElementById('autodemo-play').click()");

  // Until the last step has had its time: the bar says "Step n of n", then the last step's own length and a beat.
  const t0 = Date.now();
  let lastSeenAt = null;
  while ((Date.now() - t0) / 1000 < MAX_S) {
    await sleep(250);
    const k = await evaluate("(document.getElementById('ad-kicker') || {}).textContent || ''").catch(() => "");
    const m = /Step (\d+) of (\d+)/.exec(k);
    if (m && m[1] === m[2] && lastSeenAt === null) lastSeenAt = Date.now();
    if (lastSeenAt !== null && Date.now() - lastSeenAt > 8000) break;
  }
  await send("Page.stopScreencast");
  await sleep(300);
  if (shots.length < 10) throw new Error(`only ${shots.length} frames were captured`);

  // Frames to files, each shown until the next one arrived; ffmpeg makes a constant 30 fps video of them.
  let list = "";
  shots.sort((a, b) => a.t - b.t);
  shots.forEach((s, i) => {
    const f = join(frames, `f${String(i).padStart(6, "0")}.jpg`);
    writeFileSync(f, Buffer.from(s.data, "base64"));
    const dur = i + 1 < shots.length ? Math.max(0.001, shots[i + 1].t - s.t) : 1.0;
    list += `file '${f}'\nduration ${dur.toFixed(4)}\n`;
  });
  list += `file '${join(frames, `f${String(shots.length - 1).padStart(6, "0")}.jpg`)}'\n`;
  writeFileSync(join(work, "list.txt"), list);
  mkdirSync(dirname(OUT), { recursive: true });
  execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", join(work, "list.txt"),
    "-vf", `fps=30,scale=${WIDTH}:${HEIGHT}:flags=lanczos,format=yuv420p`, "-c:v", "libx264", "-preset", "slow",
    "-crf", "18", "-movflags", "+faststart", OUT], { stdio: "inherit" });
  const seconds = shots[shots.length - 1].t - shots[0].t;
  console.log(`${OUT}: ${shots.length} frames over ${seconds.toFixed(1)} s`);
}

main().then(() => 0, (err) => { console.error(`record-autodemo: ${err.message}`); return 1; }).then((code) => {
  try { ws && ws.close(); } catch {}
  chrome.kill("SIGTERM");
  setTimeout(() => { try { rmSync(work, { recursive: true, force: true }); } catch {} process.exit(code); }, 800);
});
