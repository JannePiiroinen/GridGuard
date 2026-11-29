// The autodemo (decision T47, docs/architecture.md "The control room's version and autodemo").
//
// A Play button walks the funnel by itself on the stack's own data in under three minutes, so a judge, a mentor
// or the stage sees the process without anyone clicking:
// - read-only: it calls GET routes only; an option is highlighted, never clicked;
// - every number in a caption is read from the API when the demo starts, never typed into the script;
// - the arrow keys (and a presenter's clicker: Page Up and Page Down) step back and forth, Space pauses the
//   clock, Esc or any click or wheel outside the caption bar stops it and hands the screen to the person;
// - the event's page opens in a frame above the morning list, so the walk never reloads the page.
// `?autodemo=1` in the address starts it on load (for a recording).
(function () {
  "use strict";

  const cfg = window.GRIDGUARD_CONFIG || {};
  const API = cfg.apiUrl || "http://localhost:8000";
  const $ = (id) => document.getElementById(id);
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const N = (v, cls = "") => `<span class="n ${cls}">${esc(v)}</span>`;
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
  const day = (iso) => new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
  const dayYear = (iso) => (iso ? new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "open");
  const hoursUntil = (iso) => Math.max(0, Math.round((new Date(iso) - Date.now()) / 36e5));
  const hours = (h) => `${Math.round(h)} h`;  // the next free look is said in hours everywhere (T40)
  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  // The short tour (`?tour=short`) for the pitch's video, under two minutes and calm enough to speak over (29.11.):
  // fewer steps, each with more time. It leaves out the funnel's rows, the queue card, the finding's title, the other
  // image kinds, the experimental view, the list of free sources and the way back to the aerial photo; the speaker
  // says those. The hosted demo plays the long tour.
  const SHORT = new URLSearchParams(location.search).get("tour") === "short";
  const T = (long, short) => (SHORT ? short : long);

  async function get(path) {
    const res = await fetch(`${API}${path}`, { signal: AbortSignal.timeout(10000) });
    if (!res.ok) throw new Error(`${path} answered ${res.status}`);
    return res.json();
  }

  const KIND_NAME = { true_colour: "true colour", scene_true_colour: "the best clear scene", false_colour: "false colour",
    change: "the change itself", radar_vh: "radar", superres_sim: "super-resolution (experimental)", orthophoto: "MML's aerial photo" };
  const KIND_ORDER = ["true_colour", "scene_true_colour", "false_colour", "change", "radar_vh", "superres_sim", "orthophoto"];
  const REGISTER = { forest_use_declaration: ["forest-use declaration", "forest-use declarations"],
    field_parcel: ["field parcel", "field parcels"], building_permit: ["building permit", "building permits"],
    soil_extraction: ["soil-extraction permit", "soil-extraction permits"],
    operator_worklist: ["row of the operator's work list", "rows of the operator's work list"],
    completion_declaration: ["completion declaration", "completion declarations"] };
  const register = (kind, n = 1) => {
    const r = REGISTER[kind] || [String(kind).replaceAll("_", " "), `${String(kind).replaceAll("_", " ")}s`];
    return n === 1 ? r[0] : r[1];
  };
  // The open registers in the order the walk shows them: who publishes each, its colour on the map, and what it
  // can explain (the engine's rules, explainers.py). A permit's point is drawn as an assumed site around it.
  const REGISTERS = [
    { kind: "forest_use_declaration", by: "the Finnish Forest Centre", color: "#2e7d32",
      what: "A declared felling explains a felling inside the declared area while the declaration is valid." },
    { kind: "field_parcel", by: "the Finnish Food Authority", color: "#d19a00",
      what: "Farming explains a change on its own field." },
    { kind: "soil_extraction", by: "the Finnish Environment Institute (SYKE)", color: "#8d5a2b",
      what: "A permitted pit explains earthworks inside it; each point is drawn as an assumed pit around it." },
    { kind: "building_permit", by: "SYKE's Ryhti register", color: "#7b4fa0",
      what: "A permit explains building work beside the line, never what stands in the right-of-way; each point is drawn as an assumed site." },
    { kind: "operator_worklist", by: "the operator's own work list", color: "#3d5560",
      what: "Planned clearing explains clearing in the right-of-way it names." },
  ];
  const REG = Object.fromEntries(REGISTERS.map((r) => [r.kind, r]));
  const regColor = (kind) => (REG[kind] ? REG[kind].color : "#5d717b");
  const swatch = (kind) => `<span aria-hidden="true" style="display:inline-block;width:.75em;height:.75em;border-radius:2px;`
    + `margin-right:.3em;vertical-align:baseline;background:${regColor(kind)}"></span>`;
  const SIM = ' <span class="n">(simulated)</span>';

  // What the finding is, in a few words, from the source that raised it (the engine's names, events.py).
  function finding(source) {
    const s = String(source || "");
    if (s.includes("row-metal-watch")) return "more metal in the right-of-way than its accepted state";
    if (s.includes("row-bright-objects")) return "metal objects in the right-of-way";
    if (s.includes("row-bare-ground")) return "bare ground in the right-of-way";
    if (s.includes("per-scene-beside")) return "a lasting change right beside the right-of-way";
    if (s.includes("per-scene")) return "a lasting change in the right-of-way";
    if (s.includes("per-pass-beside")) return "a radar change beside the right-of-way";
    if (s.includes("per-pass")) return "a radar change in the right-of-way";
    return "a change";
  }

  function km(features) {
    const R = 6371, rad = (d) => (d * Math.PI) / 180;
    let sum = 0;
    for (const f of features) {
      const c = f.geometry.coordinates;
      for (let i = 1; i < c.length; i++) {
        const [lo1, la1] = c[i - 1].map(rad), [lo2, la2] = c[i].map(rad);
        const a = Math.sin((la2 - la1) / 2) ** 2 + Math.cos(la1) * Math.cos(la2) * Math.sin((lo2 - lo1) / 2) ** 2;
        sum += 2 * R * Math.asin(Math.sqrt(a));
      }
    }
    return sum;
  }

  // Every position of a geometry, at any depth (a line, a polygon, a multipolygon).
  function coords(g, out = []) {
    const walk = (c) => (typeof c[0] === "number" ? out.push(c) : c.forEach(walk));
    if (g && g.coordinates) walk(g.coordinates);
    return out;
  }
  function centreOf(g) {
    const pts = coords(g);
    if (!pts.length) return null;
    return [pts.reduce((a, p) => a + p[0], 0) / pts.length, pts.reduce((a, p) => a + p[1], 0) / pts.length];
  }
  // A geometry's bounds, [[west, south], [east, north]], with `wide` metres added across its narrow side and
  // `slim` metres along its long side: a change along a span is long and thin, and what stands beside it matters.
  function around(g, wide, slim = wide) {
    const pts = coords(g);
    if (!pts.length) return null;
    let w = Infinity, s = Infinity, e = -Infinity, n = -Infinity;
    for (const [x, y] of pts) { w = Math.min(w, x); e = Math.max(e, x); s = Math.min(s, y); n = Math.max(n, y); }
    const my = 110570, mx = 111320 * Math.cos((((s + n) / 2) * Math.PI) / 180);
    const tall = (n - s) * my >= (e - w) * mx;
    const dx = (tall ? wide : slim) / mx, dy = (tall ? slim : wide) / my;
    return [[w - dx, s - dy], [e + dx, n + dy]];
  }

  // Where the registers are thickest along the line: the span whose surroundings hold the most kinds of register,
  // then the most entries. The walk zooms there, so each register's areas can be told apart on the map.
  const NEAR_KM = 2.2;
  const LOOK_M = 110, LOOK_ALONG_M = 25;  // the margins around a finding's change in the image step: across, along
  function densest(spanFeatures, regFeatures) {
    const pts = regFeatures.map((f) => ({ kind: f.properties.kind, c: centreOf(f.geometry) })).filter((p) => p.c);
    let best = null;
    for (const s of spanFeatures) {
      const line = s.geometry.coordinates;
      const c = line[Math.floor(line.length / 2)];
      const kx = 111.32 * Math.cos((c[1] * Math.PI) / 180), ky = 110.57;
      const kinds = new Set();
      let n = 0;
      for (const p of pts) {
        if (Math.abs((p.c[0] - c[0]) * kx) <= NEAR_KM && Math.abs((p.c[1] - c[1]) * ky) <= NEAR_KM) { kinds.add(p.kind); n++; }
      }
      const score = kinds.size * 1e5 + n;
      if (!best || score > best.score) best = { score, c };
    }
    if (!best) return null;
    const [x, y] = best.c, dx = NEAR_KM / (111.32 * Math.cos((y * Math.PI) / 180)), dy = NEAR_KM / 110.57;
    return [[x - dx, y - dy], [x + dx, y + dy]];
  }

  // ---- The data, read once when Play is pressed ----
  async function load() {
    const [spans, events, hybrid, maintenance, verify, registers] = await Promise.all([
      get("/spans"), get("/events"), get("/queue/hybrid"), get("/queue/maintenance"),
      get("/log/verify").catch(() => null),
      get("/explainers").catch(() => null),  // an older service without the route: the walk is skipped
    ]);
    const latest = new Map();
    for (const e of events) if (!latest.has(e.span_id)) latest.set(e.span_id, e);
    const byState = { explained: 0, unexplained: 0, unchecked: 0 };
    for (const e of latest.values()) byState[e.state] = (byState[e.state] || 0) + 1;
    const queue = [...hybrid, ...maintenance];
    const top = queue[0] || null;
    const explainedAll = [...latest.values()].filter((e) => e.state === "explained" && !e.simulated);
    const centre = new Map(spans.features.map((f) => {
      const c = f.geometry.coordinates;
      return [f.properties.span_id, c[Math.floor(c.length / 2)]];
    }));
    const findings = [...latest.values()].filter((e) => e.state === "unexplained").map((e) => centre.get(e.span_id)).filter(Boolean);
    const apart = (e) => {
      const c = centre.get(e.span_id);
      if (!c || !findings.length) return 0;
      return Math.min(...findings.map((f) => Math.hypot(f[0] - c[0], (f[1] - c[1]) * 2)));
    };
    const pool = explainedAll.filter((e) => e.exp_kind === "forest_use_declaration");
    const explained = (pool.length ? pool : explainedAll).sort((a, b) => apart(b) - apart(a))[0] || null;
    // A known site the site watch raised again (T57): metal grown past the accepted state, the largest growth.
    const watched = queue.filter((e) => String(e.obs_source || "").includes("row-metal-watch") && e.first_seen_at
      && (!top || e.span_id !== top.span_id)).sort((a, b) => (b.area_m2 || 0) - (a.area_m2 || 0))[0] || null;
    const local = (path) => fetch(path, { signal: AbortSignal.timeout(10000) }).then((r) => (r.ok ? r.json() : null)).catch(() => null);
    const [topDetail, explainedDetail, watchedDetail, grid, coverage] = await Promise.all([
      top ? get(`/events/${top.event_id}`) : null,
      explained ? get(`/events/${explained.event_id}`).catch(() => null) : null,
      watched ? get(`/events/${watched.event_id}`).catch(() => null) : null,
      local("data/grid.geojson"), local("data/coverage.json"),
    ]);
    const now = Date.now();
    const next = spans.features.map((f) => f.properties.next_free_pass_at).filter((t) => t && new Date(t) > now)
      .sort((a, b) => new Date(a) - new Date(b))[0] || null;
    return {
      spans, features: spans.features, latest, byState, queue, top, topDetail, explained, explainedDetail, verify,
      watched, watchedDetail, grid: grid && grid.features && grid.features.length ? grid : null, coverage,
      registers: registers && registers.features && registers.features.length ? registers : null,
      window: registers ? densest(spans.features, registers.features) : null,
      lines: [...new Set(spans.features.map((f) => f.properties.line_id))],
      km: km(spans.features), nextPass: next,
      back: queue.find((e) => e.changed_since_dismissed) || null,
      retired: [...latest.values()].filter((e) => e.state === "unexplained" && e.queue === "none").length,
    };
  }

  // ---- State while it runs ----
  let S = null;
  const live = (tok) => S && S.token === tok;

  function map() { return window.gridguardMap; }

  async function mapReady() {
    for (let i = 0; i < 300; i++) {
      const m = map();
      // The span layers are added on the map's load, so their presence means the style is ready; waiting for
      // every base-map tile as well would hold the demo while tiles stream in.
      if (m && m.getLayer && m.getLayer("spans")) return m;
      await wait(100);
    }
    throw new Error("the map did not load");
  }

  function spanFeature(spanId) { return S.D.features.find((f) => f.properties.span_id === spanId) || null; }
  function boundsOf(features) {
    const b = new maplibregl.LngLatBounds();
    for (const f of features) for (const c of f.geometry.coordinates) b.extend(c);
    return b;
  }
  const PAD = () => {
    // On a phone the bar sits outside the map (the map is scrolled below it), so only the legend needs room.
    if (innerWidth <= 760) {
      const legend = document.querySelector("main .legend");
      return { top: 30, left: 30, right: 30, bottom: (legend ? legend.offsetHeight : 0) + 24 };
    }
    const h = (S && S.bar ? S.bar.offsetHeight : 160) + 50, top = !!(S && S.bar && S.bar.classList.contains("ad-top"));
    return { top: top ? h : 70, left: 70, right: 70, bottom: top ? 70 : h };
  };

  const EMPTY = { type: "FeatureCollection", features: [] };
  const REG_COLOR = ["match", ["get", "kind"], ...REGISTERS.flatMap((r) => [r.kind, r.color]), "#5d717b"];

  function ensureFocusLayer(m) {
    if (m.getSource("ad-focus")) return;
    // The open registers, under the spans so the line stays on top; hidden until a step shows them.
    const below = m.getLayer("spans-glow") ? "spans-glow" : undefined;
    m.addSource("ad-registers", { type: "geojson", data: EMPTY });
    m.addLayer({ id: "ad-reg-fill", type: "fill", source: "ad-registers", layout: { visibility: "none" },
      paint: { "fill-color": REG_COLOR, "fill-opacity": 0.3 } }, below);
    m.addLayer({ id: "ad-reg-line", type: "line", source: "ad-registers", layout: { visibility: "none" },
      paint: { "line-color": REG_COLOR, "line-opacity": 0.6,
        "line-width": ["interpolate", ["linear"], ["zoom"], 9, 0.6, 14, 1.8] } }, below);
    // One explained change and the register entry that explains it, above the line.
    m.addSource("ad-detail", { type: "geojson", data: EMPTY });
    m.addLayer({ id: "ad-detail-fill", type: "fill", source: "ad-detail",
      paint: { "fill-color": ["get", "color"], "fill-opacity": ["get", "opacity"] } });
    m.addLayer({ id: "ad-detail-line", type: "line", source: "ad-detail",
      paint: { "line-color": ["get", "color"], "line-width": 2.5 } });
    // Fingrid's whole grid for the closing view (T59), under the spans.
    m.addSource("ad-grid", { type: "geojson", data: EMPTY });
    m.addLayer({ id: "ad-grid-line", type: "line", source: "ad-grid", layout: { visibility: "none", "line-cap": "round" },
      paint: { "line-color": "#009996", "line-opacity": 0,
        "line-width": ["interpolate", ["linear"], ["zoom"], 4, ["match", ["get", "kv"], 400, 1.6, 220, 1.2, 0.8], 8, 2.4] } }, below);
    m.addSource("ad-focus", { type: "geojson", data: EMPTY });
    m.addLayer({ id: "ad-focus-glow", type: "line", source: "ad-focus",
      paint: { "line-color": ["get", "color"], "line-opacity": 0.35, "line-blur": 2,
        "line-width": ["interpolate", ["linear"], ["zoom"], 8, 16, 12, 28, 16, 44] } });
    m.addLayer({ id: "ad-focus-line", type: "line", source: "ad-focus", layout: { "line-cap": "round" },
      paint: { "line-color": ["get", "color"], "line-width": ["interpolate", ["linear"], ["zoom"], 8, 6, 12, 9, 16, 13] } });
  }

  function focusSpan(spanId, color, maxZoom = 14.5) {
    const m = map();
    if (spanId == null) { if (m && m.getSource("ad-focus")) m.getSource("ad-focus").setData(EMPTY); return null; }
    const f = spanFeature(spanId);
    if (!m || !f) return null;
    m.getSource("ad-focus").setData({ type: "FeatureCollection",
      features: [{ type: "Feature", geometry: f.geometry, properties: { color } }] });
    m.fitBounds(boundsOf([f]), { padding: PAD(), maxZoom, duration: 2200, essential: true });
    return f;
  }

  function popup(f, html, red) {
    popupAt(boundsOf([f]).getCenter(), html, red);
  }
  function popupAt(lngLat, html, red) {
    if (S.popup) S.popup.remove();
    S.popup = new maplibregl.Popup({ closeButton: false, closeOnClick: false, className: `ad-popup${red ? " red" : ""}`,
      offset: 18, maxWidth: "320px" }).setLngLat(lngLat).setHTML(html).addTo(map());
  }

  // The registers on the map: `null` all of them, a kind to light that one, "faint" all as a backdrop, false hidden.
  function registersShow(kind) {
    const m = map();
    if (!m || !m.getLayer("ad-reg-fill")) return;
    const vis = kind === false ? "none" : "visible";
    m.setLayoutProperty("ad-reg-fill", "visibility", vis);
    m.setLayoutProperty("ad-reg-line", "visibility", vis);
    if (kind === false) return;
    const lit = ["==", ["get", "kind"], typeof kind === "string" ? kind : ""];
    const one = kind && kind !== "faint";
    m.setPaintProperty("ad-reg-fill", "fill-opacity", one ? ["case", lit, 0.5, 0.04] : kind === "faint" ? 0.08 : 0.3);
    m.setPaintProperty("ad-reg-line", "line-opacity", one ? ["case", lit, 0.95, 0.08] : kind === "faint" ? 0.2 : 0.6);
  }

  // ---- The spotlight follows its target every frame (the map moves, the page scrolls) ----
  function spot(el, opts = {}) {
    S.target = el ? { el, frame: !!opts.frame, pad: opts.pad ?? 8, soft: !!opts.soft } : null;
    // On a phone the map sits below the lists: bring the step's target onto the screen first.
    if (el && !opts.frame) {
      const r = el.getBoundingClientRect();
      if (r.top < 0 || r.bottom > innerHeight) el.scrollIntoView({ block: r.height > innerHeight ? "start" : "center", behavior: "smooth" });
    }
  }

  function followSpot() {
    if (!S) return;
    const t = S.target, sp = S.spot;
    if (t && t.el && t.el.isConnected) {
      const r = t.el.getBoundingClientRect();
      let x = r.left, y = r.top;
      if (t.frame) { const fr = S.frame.getBoundingClientRect(); x += fr.left; y += fr.top; }
      const top = Math.max(4, y - t.pad), left = Math.max(4, x - t.pad);
      const bottom = Math.min(innerHeight - 4, y + r.height + t.pad), right = Math.min(innerWidth - 4, x + r.width + t.pad);
      sp.style.top = `${top}px`;
      sp.style.left = `${left}px`;
      sp.style.width = `${Math.max(0, right - left)}px`;
      sp.style.height = `${Math.max(0, bottom - top)}px`;
      sp.classList.toggle("soft", t.soft);
      sp.classList.add("on");
      // The caption bar goes to whichever edge leaves the target more room, so it never covers what it explains.
      // When neither edge is free (the map fills a desktop screen), it stays at the bottom, except on a phone,
      // where it takes the larger side.
      if (S.bar && !(S.holdBar > performance.now())) {  // held while a frame step scrolls (scrollThenSpot)
        const need = S.bar.offsetHeight + 16, above = top, below = innerHeight - bottom;
        const toTop = below < need && (above >= need || (innerWidth <= 760 && above > below));
        S.bar.classList.toggle("ad-top", toTop);
      }
    } else {
      sp.classList.remove("on");
    }
    S.raf = requestAnimationFrame(followSpot);
  }

  // ---- The event's page in a frame above the morning list ----
  const fdoc = () => (S.frame.contentDocument || null);
  const fq = (sel) => { const d = fdoc(); return d ? d.querySelector(sel) : null; };

  function loadFrame(eventId) {
    const src = `event.html?id=${encodeURIComponent(eventId)}&embed=1`;
    if (S.frameSrc === src) return S.frameReady;
    S.frameSrc = src;
    S.frameReady = new Promise((resolve) => {
      S.frame.onload = async () => {
        const d = fdoc();
        if (d) {
          const st = d.createElement("style");
          st.textContent = "header{display:none!important} .page{padding-bottom:240px!important}"
            + " .ad-pick{box-shadow:0 0 0 3px #d4121e!important;transition:box-shadow .3s ease}";
          d.head.appendChild(st);
          d.addEventListener("keydown", onKey, true);
          d.addEventListener("keyup", onKeyUp, true);
          d.addEventListener("pointerdown", onPointer, true);
          d.addEventListener("wheel", onWheel, { capture: true, passive: true });
        }
        // Ready when the reasoning is on the page and its first image has had a moment to arrive.
        for (let i = 0; i < 80; i++) {
          const page = fq("#page");
          if (page && !page.hidden) break;
          await wait(100);
        }
        await wait(600);
        resolve();
      };
      S.frame.src = src;
    });
    return S.frameReady;
  }

  async function show(view, tok, eventId) {
    if (view === "map") { S.frame.classList.remove("on"); return true; }
    await loadFrame(eventId);
    if (!live(tok)) return false;
    S.frame.classList.add("on");
    return true;
  }

  function scrollFrameTo(el, block = "center") {
    if (el) el.scrollIntoView({ behavior: "smooth", block });
  }

  // Spots the target while the frame scrolls to it, with the caption bar held where it is until the scroll is over:
  // the bar takes whichever edge the target leaves free, so a target still sliding made it jump to the top and back.
  const SCROLL_MS = 650;
  async function scrollThenSpot(el, tok, opts = {}) {
    if (!el) return false;
    S.holdBar = performance.now() + SCROLL_MS + 150;
    spot(el, { frame: true, pad: opts.pad ?? 10 });
    scrollFrameTo(el, opts.block || "center");
    await wait(SCROLL_MS);
    return live(tok);
  }

  // A step may change its caption as it goes (the image step tells what each view is).
  function say(html, tok) {
    if (!live(tok)) return;
    const cap = $("ad-cap");
    cap.innerHTML = html;
    cap.classList.remove("ad-enter"); void cap.offsetWidth; cap.classList.add("ad-enter");
  }

  // Moves the before and after line from one place to another, eased, in the frame's own setSplit.
  async function sweep(w, from, to, ms, tok) {
    const t0 = performance.now();
    for (;;) {
      if (!live(tok)) return false;
      const k = Math.min(1, (performance.now() - t0) / ms);
      const e = k < 0.5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2;
      w.setSplit(from + (to - from) * e);
      if (k >= 1) return true;
      await new Promise((resolve) => requestAnimationFrame(resolve));
    }
  }

  // ---- The steps: each sets its whole view, so stepping back shows the same as going forward ----
  function steps(D) {
    const queued = D.queue.length;
    const t = D.top, d = D.topDetail;
    const out = [];

    out.push({ title: "The whole line, every free pass", ms: T(9500, 10000),
      caption: `GridGuard watches ${N(plural(D.lines.length, "line", "lines"))}: ${N(D.features.length)} spans, ${N(`${D.km.toFixed(0)} km`)}. `
        + `Every free Sentinel\u20111 pass is compared the moment it arrives`
        + (D.nextPass ? `; the next one is in ${N(`${hoursUntil(D.nextPass)} h`, "teal")}.` : "."),
      async enter(tok) {
        await show("map", tok);
        spot(document.querySelector("main"), { pad: -2, soft: true });
        const m = map();
        m.jumpTo({ center: [25.6, 64.6], zoom: 4.3 });
        await wait(700);
        if (!live(tok)) return;
        m.fitBounds(boundsOf(D.features), { padding: PAD(), duration: T(4500, 5000), essential: true });
      } });

    if (!SHORT) out.push({ title: "What the line shows now", ms: 9500,
      caption: `Right now ${N(plural(D.latest.size, "span", "spans"))} show a change. Open registers explain ${N(D.byState.explained, "teal")}`
        + (D.retired ? `, later passes no longer raise ${N(D.retired)}` : "")
        + `, and ${N(queued, "red")} reach a person.`,
      async enter(tok) {
        await show("map", tok);
        const m = map();
        m.fitBounds(boundsOf(D.features), { padding: PAD(), duration: 800 });
        const rows = [...$("funnel").children];
        const section = $("funnel").closest("section");
        section.scrollIntoView({ behavior: "smooth", block: "nearest" });
        spot(section, { pad: 10 });
        for (const row of rows.slice(0, 4)) {
          if (!live(tok)) return;
          rows.forEach((r) => r.classList.remove("ad-lit"));
          row.classList.add("ad-lit");
          await wait(1500);
          if (!live(tok)) return;
        }
      } });

    // Every open register on the map, one at a time: what the engine checks each change against.
    if (D.registers) {
      const count = new Map();
      for (const f of D.registers.features) count.set(f.properties.kind, (count.get(f.properties.kind) || 0) + 1);
      const order = [...REGISTERS.map((r) => r.kind).filter((k) => count.has(k)), ...[...count.keys()].filter((k) => !REG[k])];
      const simulated = new Set(D.registers.features.filter((f) => f.properties.simulated).map((f) => f.properties.kind));
      const total = D.registers.features.length;
      const INTRO = T(3600, 3000), PER = T(2900, 2400), OUTRO = T(3400, 2800);
      out.push({ title: "Every open register, on the map", ms: INTRO + order.length * PER + OUTRO,
        caption: `Each change is checked against the open registers: ${N(total.toLocaleString("en-GB"), "teal")} entries from `
          + `${N(plural(order.length, "register", "registers"))} along the lines, all of them open data.`,
        async enter(tok) {
          await show("map", tok);
          spot(document.querySelector("main"), { pad: -2, soft: true });
          registersShow(null);
          const m = map();
          m.fitBounds(boundsOf(D.features), { padding: PAD(), duration: 900, essential: true });
          await wait(1500);
          if (!live(tok)) return;
          if (D.window) m.fitBounds(D.window, { padding: PAD(), duration: 2000, essential: true });
          await wait(INTRO - 1500);
          for (const k of order) {
            if (!live(tok)) return;
            registersShow(k);
            const r = REG[k], n = count.get(k);
            say(`${swatch(k)}${N(n.toLocaleString("en-GB"))} ${register(k, n)} from ${r ? r.by : "an open register"}`
              + `${simulated.has(k) ? SIM : ""}.${r && !SHORT ? ` ${r.what}` : ""}`, tok);
            await wait(PER);
          }
          if (!live(tok)) return;
          registersShow(null);
          say(`Every change is checked against all of them: where, when and what kind must fit. Lying near one explains nothing.`, tok);
        } });
    }

    if (D.explained) {
      const e = D.explained, xd = D.explainedDetail;
      const x = xd && (xd.explainers || []).find((v) => v.role === "explains");
      const o = xd && xd.observation;
      const r = REG[e.exp_kind];
      const drawn = !!(x && x.geom && o && o.geom);
      out.push({ title: "The known is explained away", ms: T(10000, 11000),
        caption: drawn
          ? `Most change has a reason. A ${swatch(e.exp_kind)}${N(register(e.exp_kind), "teal")}${r ? ` from ${r.by}` : ""} covers this one: `
            + `the change (red) lies inside it, came after it and is the kind it declares. It never reaches a person.`
          : `Most change has a reason. Here a ${N(register(e.exp_kind), "teal")} covers it: where, when and what kind all match, `
            + `so it never reaches a person.`,
        async enter(tok) {
          await show("map", tok);
          spot(document.querySelector("main"), { pad: -2, soft: true });
          const m = map();
          if (!drawn) {
            const f = focusSpan(e.span_id, "#009996", 13.6);
            await wait(2300);
            if (!live(tok) || !f) return;
            popup(f, `<b class="mono">${esc(e.span_id)}</b> · explained<br>${esc(e.reason)}. Checked where, when and what kind.`, false);
            return;
          }
          registersShow("faint");
          m.getSource("ad-detail").setData({ type: "FeatureCollection", features: [
            { type: "Feature", geometry: x.geom, properties: { color: regColor(x.kind), opacity: 0.3 } },
            { type: "Feature", geometry: o.geom, properties: { color: "#d4121e", opacity: 0.5 } },
          ] });
          const b = new maplibregl.LngLatBounds();
          for (const c of [...coords(x.geom), ...coords(o.geom)]) b.extend(c);
          m.fitBounds(b, { padding: PAD(), maxZoom: 15.5, duration: 2400, essential: true });
          await wait(2500);
          if (!live(tok)) return;
          const id = String(x.source || "").split(":").pop();
          popupAt(centreOf(o.geom), `<b class="mono">${esc(e.span_id)}</b> · explained<br>`
            + `${swatch(x.kind)}${esc(register(x.kind).replace(/^./, (c) => c.toUpperCase()))} <span class="mono">${esc(id)}</span>, `
            + `valid ${esc(dayYear(x.valid_from))} to ${esc(dayYear(x.valid_to))}.<br>`
            + `The change, seen ${esc(dayYear(o.t_start))} to ${esc(dayYear(o.t_end))}, lies inside it.${x.simulated ? " (simulated)" : ""}`, false);
        } });
    }

    if (t) {
      if (!SHORT) out.push({ title: "Only the residual reaches a person", ms: 8000,
        caption: `A person sees only what no one can explain: ${N(plural(queued, "finding", "findings"), "red")}, each with its cheapest next step.`,
        async enter(tok) {
          await show("map", tok);
          const card = document.querySelector(`.card[data-span="${CSS.escape(t.span_id)}"]`);
          if (card) card.scrollIntoView({ behavior: "smooth", block: "center" });
          spot(card || $("queue-maintenance"), { pad: 8 });
          const f = focusSpan(t.span_id, "#d4121e");
          await wait(2300);
          if (!live(tok) || !f) return;
          popup(f, `<b class="mono">${esc(t.span_id)}</b> · for a person<br>${esc(t.reason)}`, true);
        } });

      const o = d && d.observation;
      const what = finding(o && o.source);
      const extra = o && o.source && o.source.includes("row-bright-objects") && o.magnitude != null
        ? ` (${N(`${Math.round(o.magnitude)} bright 10 m pixels`)})`
        : o && o.area_m2 ? ` (${N(`${(o.area_m2 / 10000).toFixed(2)} ha`)})` : "";
      const since = t.first_seen_at ? ` First seen ${N(day(t.first_seen_at))}` : "";
      const agree = t.passes_agreeing ? `, ${N(plural(t.passes_agreeing, "free pass", "free passes"))} agree.` : since ? "." : "";
      if (!SHORT) out.push({ title: "One finding", ms: 8500,
        caption: `${N(t.span_id, "red")}: ${what}${extra}.${since}${agree}`,
        async enter(tok) {
          if (!(await show("event", tok, t.event_id))) return;
          fdoc().scrollingElement.scrollTo({ top: 0, behavior: "smooth" });
          spot(fq(".title"), { frame: true, pad: 12 });
        } });

      const kinds = d ? [...new Set((d.images || []).map((i) => i.kind))].sort((a, b) => KIND_ORDER.indexOf(a) - KIND_ORDER.indexOf(b)) : [];
      const ways = kinds.filter((k) => k !== "superres_sim");  // the experimental view is shown and said on its own (T58)
      if (kinds.length) {
        const names = ways.map((k) => KIND_NAME[k] || k);
        const list = names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names[0];
        const img = (k, role) => (d.images || []).find((i) => i.kind === k && i.role === role);
        const year = (i) => (i && i.taken_from ? new Date(i.taken_from).getFullYear() : null);
        const y0 = year(img(kinds[0], "before")), y1 = year(img(kinds[0], "after"));
        const others = SHORT ? [] : kinds.slice(1).filter((k) => k !== "orthophoto" && k !== "superres_sim");
        const ortho = kinds.includes("orthophoto");
        const superres = !SHORT && kinds.includes("superres_sim");  // experimental and simulated (T58); the long tour only
        // Where to look: the observed change with LOOK_M on either side of it, so what stands beside and under the
        // line is in view on any screen, a phone's too, and every kind of image shows the same window.
        const view = d.observation && d.observation.geom ? around(d.observation.geom, LOOK_M, LOOK_ALONG_M) : null;
        const seenBy = String((o && o.source) || "").startsWith("sentinel-1") ? "Sentinel-1 radar" : "Sentinel-2";
        const LEAD = T(1200, 1000), ORTHO = T(5800, 5600), OTHER = 1300, SR = 6200, END = 3600;
        const SW = [900, 4200, 600, 1600, 700];  // wait, sweep, wait, sweep back, wait
        const SWEEP = SW.reduce((a, b) => a + b, 0);
        out.push({ title: "Look closer", ms: (ortho ? LEAD + ORTHO : 0) + SWEEP + others.length * OTHER + (superres ? SR : 0)
            + (ortho ? END : 0) + 400,
          caption: ortho && SHORT
            ? `${N(t.span_id, "red")}: ${what}. MML's aerial photo shows what stands there; the red line marks what the free ${seenBy} saw. © Maanmittauslaitos`
            : ortho
            ? `What stands there: MML's aerial photo, half a metre a pixel. The red line marks what the free ${seenBy} saw: ${what}. © Maanmittauslaitos`
            : y0 && y1
              ? `Before and after on the same ground: summer ${N(y0)} against summer ${N(y1)}. The line moves slowly across the site.`
              : `Before and after on the same ground. The line moves slowly across the site.`,
          async enter(tok) {
            if (!(await show("event", tok, t.event_id))) return;
            const w = S.frame.contentWindow, doc = fdoc();
            const button = (k) => doc.querySelector(`#kinds button[data-kind="${k}"]`);
            const map0 = () => (w.gridguardCompare || [])[0];
            const choose = (k) => { const b = button(k); if (b && b.getAttribute("aria-pressed") !== "true") b.click(); };
            const frame = (ms) => { const m = map0(); if (m && view) m.fitBounds(view, { padding: 12, duration: ms, essential: true }); };
            const box = fq("#compare-row .box");
            S.holdBar = performance.now() + LEAD + 150;
            spot(box, { frame: true, pad: 8 });
            scrollFrameTo(box, "start");
            if (typeof w.setSplit !== "function") return;
            if (ortho) {
              // The whole image box first, then in to the site.
              choose("orthophoto");
              await wait(LEAD);
              if (!live(tok)) return;
              frame(2600);
              await wait(ORTHO);
              if (!live(tok)) return;
            }
            // A calm look at what every free pass compares: the line sweeps across the site and back.
            choose(kinds[0]);
            frame(0);
            w.setSplit(0.78);
            if (ortho) {
              say(y0 && y1
                ? `What every free pass compares: Sentinel-2, summer ${N(y0)} against summer ${N(y1)}, 10 m a pixel. The line moves slowly across the site.`
                : `What every free pass compares, before and after on the same ground.`, tok);
            }
            await wait(SW[0]);
            if (!(await sweep(w, 0.78, 0.18, SW[1], tok))) return;
            await wait(SW[2]);
            if (!(await sweep(w, 0.18, 0.5, SW[3], tok))) return;
            await wait(SW[4]);
            if (!live(tok)) return;
            if (others.length) {
              say(`The same place processed ${N(plural(ways.length, "way", "ways"))}: ${esc(list)}.`, tok);
              for (const k of others) {
                choose(k);
                frame(0);
                await wait(OTHER);
                if (!live(tok)) return;
              }
            }
            if (superres) {
              // What a super-resolution model would add, said with the team's own measured result (T28, T58).
              choose("superres_sim");
              frame(0);
              say(`${N("Experimental", "amber")}: free Sentinel-2 sharpened to 2.5 m, as a model such as SEN2SR would. `
                + `Simulated, and open to interpretation: in the team's own test such models saw no more than this, and invented edges.`, tok);
              await wait(SR);
              if (!live(tok)) return;
            }
            if (ortho && END) {
              choose("orthophoto");
              frame(0);
              say(`Free data found it on its own; the aerial photo shows what is there. © Maanmittauslaitos`, tok);
            }
          } });
      }

      // Every free measurement on the span, side by side: the event page's own verdict for each (raised the event,
      // also sees a change, sees no change), read from the page the viewer sees.
      if (!SHORT && d && (d.sources || []).length) {
        const missions = [...new Set(d.sources.map((x) => String(x.source))
          .map((s) => (s.startsWith("sentinel-1") ? "Sentinel-1" : s.startsWith("sentinel-2") ? "Sentinel-2" : null)).filter(Boolean))];
        const from = missions.length ? ` from ${missions.join(" and ")}` : "";
        out.push({ title: "Every free source on the span", ms: 8500,
          caption: `Every free measurement on this span${from}, side by side, each with its data age.`,
          async enter(tok) {
            if (!(await show("event", tok, t.event_id))) return;
            const list = fq("#sources");
            if (!(await scrollThenSpot(list, tok))) return;
            const items = [...fdoc().querySelectorAll("#sources li")];
            const raised = items.filter((li) => /raised the event/.test(li.textContent)).length;
            const also = items.filter((li) => li.querySelector(".agree")).length - raised;
            const quiet = items.filter((li) => li.querySelector(".quiet")).length;
            if (raised + also + quiet) {
              say(`${N(items.length)} free measurements on this span${from}: ${N(raised, "red")} raised it, `
                + `${N(also)} more ${also === 1 ? "sees" : "see"} a change and ${N(quiet)} ${quiet === 1 ? "sees" : "see"} none. Each says its data age.`, tok);
            }
          } });
      }

      if (d) {
        const nearby = (d.explainers || []).filter((x) => x.role !== "explains");
        const permit = nearby.some((x) => (x.kind === "building_permit" || x.kind === "soil_extraction")
          && (!x.valid_to || new Date(x.valid_to) >= Date.now()));
        const rejected = (d.event.explanation_rejected || []).length;
        // Every register in the stack, each with what of it touches the span: "no field parcel", "2 building permits
        // (ended 1995)". Without the registers route, only the kinds found near the span.
        const known = D.registers ? new Set(D.registers.features.map((f) => f.properties.kind)) : new Set(nearby.map((x) => x.kind));
        const kinds = [...REGISTERS.map((r) => r.kind).filter((k) => known.has(k)), ...[...known].filter((k) => !REG[k])];
        const said = kinds.map((k) => {
          const xs = nearby.filter((x) => x.kind === k);
          if (!xs.length) return `no ${register(k)}`;
          const ended = xs.every((x) => x.valid_to && new Date(x.valid_to) < Date.now());
          const last = ended ? Math.max(...xs.map((x) => new Date(x.valid_to).getFullYear())) : null;
          return `${N(xs.length)} ${register(k, xs.length)}${ended ? ` (ended ${N(last)})` : ""}`;
        });
        const listing = said.length > 1 ? `${said.slice(0, -1).join(", ")} and ${said[said.length - 1]}` : said[0] || "";
        const caption = !kinds.length
          ? `No forest-use declaration, field parcel or permit covers it. That is why a person sees it.`
          : rejected
            ? `Checked against every register: ${listing} touch the span, and the claim does not fit the change: ${esc(t.reason.replace(/^Not explained: /, ""))}.`
            : permit
              ? `Checked against every register: ${listing} touch the span. A permit says the work is lawful, not that the operator agreed to it in its own right-of-way, so it never explains what is inside.`
              : `Checked against every register: ${listing} touch the span. Nothing covers the change, so a person looks.`;
        out.push({ title: "Why no register explains it", ms: T(9000, 10000), caption,
          async enter(tok) {
            if (!(await show("event", tok, t.event_id))) return;
            await scrollThenSpot(fq("#why"), tok, { pad: 16 });
          } });

        const c = d.event.action_costs || {};
        const parts = [];
        if (c.wait_free && c.wait_free.delay_h != null) parts.push(`the next free look in ${N(hours(c.wait_free.delay_h), "teal")} at no cost`);
        else if (t.next_free_pass_at) parts.push(`the next free pass in ${N(`${hoursUntil(t.next_free_pass_at)} h`, "teal")} at no cost`);
        if (c.image) parts.push(`an ICEYE image in about ${N(hours(c.image.delay_h ?? 27))}`);
        if (c.visit) parts.push(`a crew${c.visit.delay_h != null ? ` in about ${N(hours(c.visit.delay_h))}` : ""}`);
        if (parts.length) {
          const said = parts.length > 1 ? `${parts.slice(0, -1).join(", ")} or ${parts[parts.length - 1]}` : parts[0];
          const PICK = 1500, KNOWN = T(5200, 6500);
          out.push({ title: "A person decides", ms: SCROLL_MS + 3 * PICK + KNOWN + 400,
            caption: `${said.charAt(0).toUpperCase()}${said.slice(1)}. A person decides; nothing is paid before that.`,
            async enter(tok) {
              if (!(await show("event", tok, t.event_id))) return;
              const section = fq("#options");
              if (!(await scrollThenSpot(section, tok))) return;
              const all = [...(fdoc().querySelectorAll("#options .option") || [])];
              const options = all.slice(0, 3);
              const pick = (opt) => {
                all.forEach((x) => x.classList.remove("ad-pick"));
                if (opt) { opt.classList.add("ad-pick"); spot(opt, { frame: true, pad: 6 }); }
              };
              for (const opt of options) {
                if (!live(tok)) return;
                pick(opt);
                await wait(PICK);
              }
              if (!live(tok)) return;
              // A known site (T56): what a person would press for a yard everyone knows. Highlighted, never clicked.
              const known = fdoc().querySelector("#options .option.accept");
              if (known) {
                pick(known);
                say(`For a site everyone knows, such as this yard, a person presses ${N("No action: known site")}. `
                  + `What is there now becomes its normal: no crew, no image, and not a false alarm.`, tok);
                await wait(KNOWN);
                if (!live(tok)) return;
              }
              pick(null);
              spot(section, { frame: true, pad: 8 });
            } });
        }
      }
    }

    const wd = D.watchedDetail, we = D.watched;
    if (we && wd && wd.observation) {
      const rule = wd.site_watch || {};
      const area = Math.round(we.area_m2 || wd.observation.area_m2 || 0);
      const wview = wd.observation.geom ? around(wd.observation.geom, LOOK_M, LOOK_M) : null;
      const hasOrtho = (wd.images || []).some((i) => i.kind === "orthophoto");
      const threshold = rule.min_new_m2 ? `at least ${N(`${rule.min_new_m2} m²`)} more, held on ${N(plural(rule.min_orbits, "orbit", "orbits"))}` : "a clear growth";
      out.push({ title: "Quiet until something moves", ms: 12500,
        caption: `${N(we.span_id, "red")} is a known site too: its summer is its accepted normal, and pass after pass it stayed quiet. `
          + `From ${N(day(we.first_seen_at))}, ${N(`${area} m²`, "red")} more metal stayed${we.passes_agreeing ? `, seen on ${N(plural(we.passes_agreeing, "pass", "passes"))} since` : ""}.`,
        async enter(tok) {
          if (!(await show("event", tok, we.event_id))) return;
          const w = S.frame.contentWindow, doc = fdoc();
          const box = fq("#compare-row .box") || fq(".title");
          S.holdBar = performance.now() + 1050;
          spot(box, { frame: true, pad: 8 });
          scrollFrameTo(box, "start");
          if (hasOrtho) {
            const b = doc.querySelector('#kinds button[data-kind="orthophoto"]');
            if (b && b.getAttribute("aria-pressed") !== "true") b.click();
          }
          await wait(900);
          if (!live(tok)) return;
          if (hasOrtho) {
            const m = (w.gridguardCompare || [])[0];
            if (m && wview) m.fitBounds(wview, { padding: 12, duration: 2400, essential: true });
          }
          await wait(T(5600, 6000));
          if (!live(tok)) return;
          say(`The same site does not alarm on every pass. It comes back only when clearly more metal stays: ${threshold}, `
            + `as when containers or wrecks are brought in. The red marks the new metal.`, tok);
        } });
    }

    if (D.verify && D.verify.checked != null) {
      out.push({ title: "Every decision is chained", ms: 7000,
        caption: `Every change and every decision is chained in a tamper-evident log: ${N(`${D.verify.checked} links`)} verified ${D.verify.ok ? "intact" : "with a break"}.`,
        async enter(tok) {
          const b = $("ledger");
          spot(b && !b.hidden ? b : null, { pad: 6 });
          await wait(900);
          if (live(tok) && b && !b.hidden) b.click();  // GET /log/verify: recomputes every link, writes nothing
        } });
    }

    if (D.back && !SHORT) {
      out.push({ title: "It comes back if it changes", ms: 8000,
        caption: `${N(D.back.span_id, "red")} was dismissed as nothing there, then the change began again: it is back in the queue, marked so.`,
        async enter(tok) {
          if (!(await show("event", tok, D.back.event_id))) return;
          await scrollThenSpot(fq("#decision"), tok, { pad: 8 });
        } });
    }

    const cov = D.coverage;
    if (D.grid && cov && cov.grid_km) {
      out.push({ title: "The whole grid", ms: 11000,
        caption: `Today ${N(plural(D.lines.length, "line", "lines"))}, ${N(`${D.km.toFixed(0)} km`)}. The same free passes cover all `
          + `${N(`${Math.round(cov.grid_km).toLocaleString("en-GB")} km`, "teal")} of Fingrid's grid as OpenStreetMap tags it: `
          + `by ESA's published plans a free look every ${N(hours(cov.gap_h_median), "teal")} at the median, within ${N(hours(cov.gap_h_p95))} on 95% of it.`,
        async enter(tok) {
          await show("map", tok);
          spot(document.querySelector("main"), { pad: -2, soft: true });
          const m = map();
          m.setLayoutProperty("ad-grid-line", "visibility", "visible");
          m.setPaintProperty("ad-grid-line", "line-opacity", 0);
          focusSpan(null);
          const gb = new maplibregl.LngLatBounds();
          for (const f of D.grid.features) for (const c of f.geometry.coordinates) gb.extend(c);
          m.fitBounds(gb, { padding: PAD(), duration: 4200, essential: true });
          // The grid lights up as the camera rises.
          const t0 = performance.now();
          for (;;) {
            if (!live(tok)) return;
            const k = Math.min(1, (performance.now() - t0) / 3600);
            m.setPaintProperty("ad-grid-line", "line-opacity", 0.85 * k);
            if (k >= 1) break;
            await new Promise((resolve) => requestAnimationFrame(resolve));
          }
        } });
    }

    const regs = D.registers ? D.registers.features.length : null;
    out.push({ title: "GridGuard", ms: T(9000, 6500),
      caption: `Your turn: click anywhere to explore the control room, or press ${N("▶")} to watch again.`,
      async enter(tok) {
        await show("map", tok);
        spot(null);
        const m = map();
        if (D.grid && m.getLayer("ad-grid-line")) {
          m.setLayoutProperty("ad-grid-line", "visibility", "visible");
          m.setPaintProperty("ad-grid-line", "line-opacity", 0.5);
        } else {
          m.fitBounds(boundsOf(D.features), { padding: PAD(), duration: 1600, essential: true });
        }
        const card = document.createElement("div");
        card.className = "ad-card";
        card.setAttribute("role", "status");
        const stat = (n, label, cls = "") => `<div><b class="${cls}">${esc(n)}</b><span>${esc(label)}</span></div>`;
        card.innerHTML = `<div class="ad-card-in">
            <div class="ad-card-brand">GridGuard</div>
            <p class="ad-card-line">Every free pass compared.<br>The known explained away.<br><em>Only the unexplained reaches a person.</em></p>
            <div class="ad-card-stats">
              ${stat(`${D.km.toFixed(0)} km`, "watched on every free pass")}
              ${regs != null ? stat(regs.toLocaleString("en-GB"), "open register entries checked", "teal") : ""}
              ${stat(D.latest.size, "spans with a change")}
              ${stat(queued, queued === 1 ? "for a person" : "for a person to decide", "red")}
            </div>
            <p class="ad-card-foot">Team 18 · CASSINI Hackathon Finland 2026 · Contains modified Copernicus Sentinel data 2026 ·
              © Maanmittauslaitos · © OpenStreetMap contributors</p>
          </div>`;
        document.body.appendChild(card);
        S.card = card;
        requestAnimationFrame(() => card.classList.add("on"));
      } });
    return out;
  }

  // ---- The caption bar ----
  const ICONS = {
    prev: '<svg width="18" height="18" viewBox="0 0 20 20" aria-hidden="true"><path d="M12.5 4 L6.5 10 L12.5 16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    next: '<svg width="18" height="18" viewBox="0 0 20 20" aria-hidden="true"><path d="M7.5 4 L13.5 10 L7.5 16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    pause: '<svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><rect x="3" y="2" width="3.6" height="12" rx="1" fill="currentColor"/><rect x="9.4" y="2" width="3.6" height="12" rx="1" fill="currentColor"/></svg>',
    play: '<svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d="M4 2.2 L13.5 8 L4 13.8 Z" fill="currentColor"/></svg>',
    stop: '<svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d="M3.5 3.5 L12.5 12.5 M12.5 3.5 L3.5 12.5" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
  };

  function buildBar() {
    const bar = document.createElement("div");
    bar.className = "ad-bar";
    bar.setAttribute("role", "region");
    bar.setAttribute("aria-label", "Autodemo");
    bar.innerHTML = `<div class="ad-progress" id="ad-progress"></div>
      <div class="ad-body">
        <div class="ad-text" aria-live="polite"><div class="ad-kicker" id="ad-kicker"></div><div class="ad-cap" id="ad-cap"></div></div>
        <div class="ad-ctrl">
          <button type="button" id="ad-prev" title="Previous step (←)" aria-label="Previous step">${ICONS.prev}</button>
          <button type="button" id="ad-pause" class="main" title="Pause (Space)" aria-label="Pause">${ICONS.pause}</button>
          <button type="button" id="ad-next" title="Next step (→)" aria-label="Next step">${ICONS.next}</button>
          <button type="button" id="ad-stop" title="Stop and explore (Esc)" aria-label="Stop the demo">${ICONS.stop}</button>
        </div>
      </div>
      <div class="ad-keys"><span><kbd>←</kbd><kbd>→</kbd>step</span><span><kbd>Space</kbd>pause</span><span><kbd>Esc</kbd>stop</span>
        <span>Read-only: the demo decides nothing and orders nothing. Click anywhere to explore.</span></div>`;
    document.body.appendChild(bar);
    bar.addEventListener("mousedown", (e) => e.preventDefault());  // a click on the bar keeps the keys on the page
    bar.querySelector("#ad-prev").onclick = () => go(S.i - 1);
    bar.querySelector("#ad-next").onclick = () => go(S.i + 1);
    bar.querySelector("#ad-pause").onclick = () => togglePause();
    bar.querySelector("#ad-stop").onclick = () => stop();
    return bar;
  }

  function renderBar(enter) {
    const st = S.steps[S.i];
    $("ad-progress").innerHTML = S.steps.map((_, i) =>
      `<i class="${i < S.i ? "done" : ""}" data-step="${i}" title="Step ${i + 1}">${i === S.i ? "<b></b>" : ""}</i>`).join("");
    $("ad-progress").querySelectorAll("i").forEach((el) => el.addEventListener("click", () => go(Number(el.dataset.step))));
    $("ad-kicker").innerHTML = `<b>Step ${S.i + 1} of ${S.steps.length}</b> · ${esc(st.title)}`;
    const cap = $("ad-cap");
    cap.innerHTML = st.caption;
    if (enter) { cap.classList.remove("ad-enter"); void cap.offsetWidth; cap.classList.add("ad-enter"); }
    $("ad-prev").disabled = S.i === 0;
    $("ad-next").disabled = S.i === S.steps.length - 1;
    paintPause();
  }

  function paintPause() {
    const b = $("ad-pause");
    const playing = S.playing && !S.atEnd;
    b.innerHTML = playing ? ICONS.pause : ICONS.play;
    b.title = playing ? "Pause (Space)" : S.atEnd ? "Play again from the start" : "Play (Space)";
    b.setAttribute("aria-label", playing ? "Pause" : "Play");
  }

  function tick() {
    if (!S || !S.playing || S.atEnd) return;
    const st = S.steps[S.i];
    S.elapsed += 100;
    const fill = $("ad-progress").querySelector("b");
    if (fill) fill.style.width = `${Math.min(100, (S.elapsed / st.ms) * 100)}%`;
    if (S.elapsed < st.ms) return;
    if (S.i < S.steps.length - 1) go(S.i + 1);
    else { S.atEnd = true; paintPause(); }
  }

  function reset() {
    const prev = S.steps[S.i];
    if (prev && prev.leave) { try { prev.leave(); } catch {} }
    document.querySelectorAll(".funnel .ad-lit").forEach((r) => r.classList.remove("ad-lit"));
    const d = S.frame && fdoc();
    if (d) d.querySelectorAll(".ad-pick").forEach((x) => x.classList.remove("ad-pick"));
    if (S.popup) { S.popup.remove(); S.popup = null; }
    const m = map();
    if (m && m.getSource("ad-focus")) m.getSource("ad-focus").setData(EMPTY);
    if (m && m.getSource("ad-detail")) m.getSource("ad-detail").setData(EMPTY);
    registersShow(false);
    if (m && m.getLayer("ad-grid-line")) {
      m.setLayoutProperty("ad-grid-line", "visibility", "none");
      m.setPaintProperty("ad-grid-line", "line-opacity", 0);
    }
    if (S.card) { S.card.remove(); S.card = null; }
    S.target = null;
  }

  async function go(i) {
    if (!S) return;
    i = Math.max(0, Math.min(S.steps.length - 1, i));
    reset();
    const tok = ++S.token;
    S.i = i;
    S.elapsed = 0;
    S.atEnd = false;
    renderBar(true);
    try { await S.steps[i].enter(tok); } catch (err) { console.warn("autodemo step", i + 1, err); }
  }

  function togglePause() {
    if (!S) return;
    if (S.atEnd) { S.playing = true; go(0); return; }
    S.playing = !S.playing;
    paintPause();
  }

  // ---- Keys, and the hand-over on any click ----
  function onKey(e) {
    if (!S) return;
    const k = e.key;
    if (k === "ArrowRight" || k === "PageDown") go(S.i + 1);
    else if (k === "ArrowLeft" || k === "PageUp") go(S.i - 1);
    else if (k === " " || k === "Spacebar") togglePause();
    else if (k === "Escape") stop();
    else if (k === "Home") go(0);
    else if (k === "End") go(S.steps.length - 1);
    else return;
    e.preventDefault();
    e.stopPropagation();
  }
  function onKeyUp(e) {
    if (S && (e.key === " " || e.key === "Spacebar")) { e.preventDefault(); e.stopPropagation(); }
  }
  function onPointer(e) {
    if (!S || (e.target && e.target.closest && e.target.closest(".ad-bar"))) return;
    stop();
  }
  function onWheel(e) {
    if (!S || (e.target && e.target.closest && e.target.closest(".ad-bar"))) return;
    stop();
  }

  const WELCOME = new URLSearchParams(location.search).get("welcome") === "1";

  function welcome() {
    const el = document.createElement("div");
    el.className = "ad-welcome";
    el.setAttribute("role", "status");
    el.innerHTML = `<b>GridGuard, live</b> on Fingrid's two 110 kV lines. The tour plays by itself;
      <span>click anywhere to explore on your own, or press <kbd>▶ Play demo</kbd> to watch it again.</span>`;
    document.body.appendChild(el);
    return el;
  }

  function hintPlay() {
    const btn = $("autodemo-play");
    if (!btn) return;
    btn.classList.add("ad-hint");
    const tip = document.createElement("div");
    tip.className = "ad-tip";
    tip.textContent = "Watch the tour again";
    document.body.appendChild(tip);
    const r = btn.getBoundingClientRect();
    tip.style.left = `${Math.max(8, r.left + r.width / 2 - 120)}px`;
    tip.style.top = `${r.bottom + 10}px`;
    setTimeout(() => { btn.classList.remove("ad-hint"); tip.remove(); }, 9000);
  }

  function stop() {
    if (!S) return;
    const s = S;
    const onEvent = s.frame.classList.contains("on") ? s.frameSrc : null;
    reset();
    clearInterval(s.clock);
    cancelAnimationFrame(s.raf);
    s.token++;
    window.removeEventListener("keydown", onKey, true);
    window.removeEventListener("keyup", onKeyUp, true);
    document.removeEventListener("pointerdown", onPointer, true);
    document.removeEventListener("wheel", onWheel, true);
    s.bar.remove();
    s.spot.remove();
    if (s.welcome) s.welcome.remove();
    S = null;
    try { const u = new URL(location.href); if (u.searchParams.has("autodemo")) { u.searchParams.delete("autodemo"); history.replaceState(null, "", u); } } catch {}
    // On an event's page the person goes on exploring that page; on the morning list, it stays as it is.
    if (onEvent) location.href = onEvent.replace("&embed=1", "");
    else { s.frame.remove(); if (WELCOME) hintPlay(); }
    $("autodemo-play").focus({ preventScroll: true });
  }

  async function start() {
    if (S) return;
    const btn = $("autodemo-play");
    const label = btn.innerHTML;
    btn.setAttribute("aria-busy", "true");
    btn.lastChild.textContent = "Preparing…";
    let D;
    try {
      const m = await mapReady();
      ensureFocusLayer(m);
      D = await load();
    } catch (err) {
      btn.removeAttribute("aria-busy");
      btn.innerHTML = label;
      const bar = document.createElement("div");
      bar.className = "ad-bar";
      bar.innerHTML = `<div class="ad-cap ad-error">The demo needs the service and the map: ${esc(err.message || err)}.</div>`;
      document.body.appendChild(bar);
      setTimeout(() => bar.remove(), 5000);
      return;
    }
    btn.removeAttribute("aria-busy");
    btn.innerHTML = label;
    if (D.registers) map().getSource("ad-registers").setData(D.registers);
    if (D.grid) map().getSource("ad-grid").setData(D.grid);
    const header = document.querySelector("header");
    document.documentElement.style.setProperty("--ad-top", `${header ? header.offsetHeight : 64}px`);
    const frame = document.createElement("iframe");
    frame.className = "ad-frame";
    frame.title = "The event's reasoning";
    document.body.appendChild(frame);
    const sp = document.createElement("div");
    sp.className = "ad-spot";
    document.body.appendChild(sp);
    S = { D, steps: steps(D), i: 0, token: 0, playing: true, atEnd: false, elapsed: 0,
      frame, spot: sp, frameSrc: null, frameReady: null, popup: null, target: null };
    S.bar = buildBar();
    if (WELCOME) {
      S.welcome = welcome();
      const w = S.welcome;
      setTimeout(() => { w.classList.add("gone"); setTimeout(() => w.remove(), 600); }, 16000);
    }
    if (D.top) loadFrame(D.top.event_id);  // the first event's page loads while the map steps run
    window.addEventListener("keydown", onKey, true);
    window.addEventListener("keyup", onKeyUp, true);
    document.addEventListener("pointerdown", onPointer, true);
    document.addEventListener("wheel", onWheel, { capture: true, passive: true });
    if (document.activeElement && document.activeElement !== document.body) document.activeElement.blur();
    S.clock = setInterval(tick, 100);
    S.raf = requestAnimationFrame(followSpot);
    go(0);
  }

  const btn = $("autodemo-play");
  if (btn) btn.addEventListener("click", (e) => { e.stopPropagation(); start(); });
  if (new URLSearchParams(location.search).get("autodemo") === "1") start();
})();
