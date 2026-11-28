// The autodemo (decision T47, docs/architecture.md "The control room's version and autodemo").
//
// A Play button walks the funnel by itself on the stack's own data in about 90 seconds, so a judge, a mentor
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
  const hoursUntil = (iso) => Math.max(0, Math.round((new Date(iso) - Date.now()) / 36e5));
  const hours = (h) => `${Math.round(h)} h`;  // the next free look is said in hours everywhere (T40)
  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  async function get(path) {
    const res = await fetch(`${API}${path}`, { signal: AbortSignal.timeout(10000) });
    if (!res.ok) throw new Error(`${path} answered ${res.status}`);
    return res.json();
  }

  const KIND_NAME = { true_colour: "true colour", scene_true_colour: "the best clear scene", false_colour: "false colour",
    change: "the change itself", radar_vh: "radar", orthophoto: "MML's aerial photo" };
  const KIND_ORDER = ["true_colour", "scene_true_colour", "false_colour", "change", "radar_vh", "orthophoto"];
  const REGISTER = { forest_use_declaration: ["forest-use declaration", "forest-use declarations"],
    field_parcel: ["field parcel", "field parcels"], building_permit: ["building permit", "building permits"],
    soil_extraction: ["soil-extraction permit", "soil-extraction permits"],
    operator_worklist: ["row of the operator's work list", "rows of the operator's work list"],
    completion_declaration: ["completion declaration", "completion declarations"] };
  const register = (kind, n = 1) => {
    const r = REGISTER[kind] || [String(kind).replaceAll("_", " "), `${String(kind).replaceAll("_", " ")}s`];
    return n === 1 ? r[0] : r[1];
  };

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

  // ---- The data, read once when Play is pressed ----
  async function load() {
    const [spans, events, hybrid, maintenance, verify] = await Promise.all([
      get("/spans"), get("/events"), get("/queue/hybrid"), get("/queue/maintenance"),
      get("/log/verify").catch(() => null),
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
    const [topDetail] = await Promise.all([top ? get(`/events/${top.event_id}`) : null]);
    const now = Date.now();
    const next = spans.features.map((f) => f.properties.next_free_pass_at).filter((t) => t && new Date(t) > now)
      .sort((a, b) => new Date(a) - new Date(b))[0] || null;
    return {
      spans, features: spans.features, latest, byState, queue, top, topDetail, explained, verify,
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
  const PAD = () => ({ top: 70, left: 70, right: 70, bottom: (S && S.bar ? S.bar.offsetHeight : 160) + 50 });

  function ensureFocusLayer(m) {
    if (m.getSource("ad-focus")) return;
    m.addSource("ad-focus", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    m.addLayer({ id: "ad-focus-glow", type: "line", source: "ad-focus",
      paint: { "line-color": ["get", "color"], "line-opacity": 0.35, "line-blur": 2,
        "line-width": ["interpolate", ["linear"], ["zoom"], 8, 16, 12, 28, 16, 44] } });
    m.addLayer({ id: "ad-focus-line", type: "line", source: "ad-focus", layout: { "line-cap": "round" },
      paint: { "line-color": ["get", "color"], "line-width": ["interpolate", ["linear"], ["zoom"], 8, 6, 12, 9, 16, 13] } });
  }

  function focusSpan(spanId, color, maxZoom = 14.5) {
    const m = map();
    const f = spanFeature(spanId);
    if (!m || !f) return null;
    m.getSource("ad-focus").setData({ type: "FeatureCollection",
      features: [{ type: "Feature", geometry: f.geometry, properties: { color } }] });
    m.fitBounds(boundsOf([f]), { padding: PAD(), maxZoom, duration: 2200, essential: true });
    return f;
  }

  function popup(f, html, red) {
    if (S.popup) S.popup.remove();
    const b = boundsOf([f]);
    S.popup = new maplibregl.Popup({ closeButton: false, closeOnClick: false, className: `ad-popup${red ? " red" : ""}`,
      offset: 18, maxWidth: "320px" }).setLngLat(b.getCenter()).setHTML(html).addTo(map());
  }

  // ---- The spotlight follows its target every frame (the map moves, the page scrolls) ----
  function spot(el, opts = {}) {
    S.target = el ? { el, frame: !!opts.frame, pad: opts.pad ?? 8, soft: !!opts.soft } : null;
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

    out.push({ title: "The whole line, every free pass", ms: 9500,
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
        m.fitBounds(boundsOf(D.features), { padding: PAD(), duration: 4500, essential: true });
      } });

    out.push({ title: "What the line shows now", ms: 9500,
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

    if (D.explained) {
      const e = D.explained;
      out.push({ title: "The known is explained away", ms: 9000,
        caption: `Most change has a reason. Here a ${N(register(e.exp_kind), "teal")} covers it: where, when and what kind all match, `
          + `so it never reaches a person.`,
        async enter(tok) {
          await show("map", tok);
          spot(document.querySelector("main"), { pad: -2, soft: true });
          const f = focusSpan(e.span_id, "#009996", 13.6);
          await wait(2300);
          if (!live(tok) || !f) return;
          popup(f, `<b class="mono">${esc(e.span_id)}</b> · explained<br>${esc(e.reason)}. Checked where, when and what kind.`, false);
        } });
    }

    if (t) {
      out.push({ title: "Only the residual reaches a person", ms: 8000,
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
      out.push({ title: "One finding", ms: 8500,
        caption: `${N(t.span_id, "red")}: ${what}${extra}.${since}${agree}`,
        async enter(tok) {
          if (!(await show("event", tok, t.event_id))) return;
          fdoc().scrollingElement.scrollTo({ top: 0, behavior: "smooth" });
          spot(fq(".title"), { frame: true, pad: 12 });
        } });

      const kinds = d ? [...new Set((d.images || []).map((i) => i.kind))].sort((a, b) => KIND_ORDER.indexOf(a) - KIND_ORDER.indexOf(b)) : [];
      if (kinds.length) {
        const names = kinds.map((k) => KIND_NAME[k] || k);
        const list = names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names[0];
        const img = (k, role) => (d.images || []).find((i) => i.kind === k && i.role === role);
        const year = (i) => (i && i.taken_from ? new Date(i.taken_from).getFullYear() : null);
        const y0 = year(img(kinds[0], "before")), y1 = year(img(kinds[0], "after"));
        const others = kinds.slice(1).filter((k) => k !== "orthophoto");
        const ortho = kinds.includes("orthophoto");
        // Where to look: the middle of the observed change, so the zoom lands on the finding.
        const pts = [];
        const walk = (c) => (typeof c[0] === "number" ? pts.push(c) : c.forEach(walk));
        if (d.observation && d.observation.geom) walk(d.observation.geom.coordinates);
        const focus = pts.length ? [pts.reduce((a, p) => a + p[0], 0) / pts.length, pts.reduce((a, p) => a + p[1], 0) / pts.length] : null;
        out.push({ title: "Look closer", ms: 6900 + others.length * 1300 + (ortho ? 5600 : 0) + 2600 + 4200,
          caption: y0 && y1
            ? `Before and after on the same ground: summer ${N(y0)} against summer ${N(y1)}. The line moves slowly across the site.`
            : `Before and after on the same ground. The line moves slowly across the site.`,
          async enter(tok) {
            if (!(await show("event", tok, t.event_id))) return;
            const w = S.frame.contentWindow, doc = fdoc();
            const button = (k) => doc.querySelector(`#kinds button[data-kind="${k}"]`);
            const map0 = () => (w.gridguardCompare || [])[0];
            const box = fq("#compare-row .box");
            scrollFrameTo(box, "start");
            spot(box, { frame: true, pad: 8 });
            const first = button(kinds[0]);
            if (first && first.getAttribute("aria-pressed") !== "true") { first.click(); await wait(800); }
            if (!live(tok) || typeof w.setSplit !== "function") return;
            w.setSplit(0.78);
            await wait(800);
            // A calm look: zoom in on the finding, then sweep the line across it and back.
            const m = map0();
            if (m) m.easeTo({ zoom: m.getZoom() + 1, center: focus || m.getCenter(), duration: 2200, essential: true });
            await wait(2400);
            if (!(await sweep(w, 0.78, 0.18, 4600, tok))) return;
            await wait(700);
            if (!(await sweep(w, 0.18, 0.5, 1800, tok))) return;
            await wait(900);
            if (!live(tok)) return;
            if (others.length) {
              say(`The same place processed ${N(plural(kinds.length, "way", "ways"))}: ${esc(list)}.`, tok);
              for (const k of others) {
                const b = button(k);
                if (b) b.click();
                await wait(1300);
                if (!live(tok)) return;
              }
            }
            if (ortho) {
              say(`MML's aerial photo, half a metre a pixel: what is actually there. © Maanmittauslaitos`, tok);
              button("orthophoto").click();
              await wait(1100);
              const mo = map0();
              if (mo) mo.easeTo({ zoom: mo.getZoom() + 1.5, center: focus || mo.getCenter(), duration: 2800, essential: true });
              await wait(4500);
              if (!live(tok)) return;
            }
            say(`Back to the free satellite image: this is what every pass compares.`, tok);
            if (first) first.click();
            await wait(900);
            if (live(tok)) w.setSplit(0.5);
          },
          leave() {
            const first = fq("#kinds button");
            if (first && first.getAttribute("aria-pressed") !== "true") first.click();
          } });
      }

      if (d) {
        const nearby = (d.explainers || []).filter((x) => x.role !== "explains");
        const counts = {};
        for (const x of nearby) counts[x.kind] = (counts[x.kind] || 0) + 1;
        const listed = Object.entries(counts).map(([k, n]) => `${n} ${register(k, n)}`);
        const permit = nearby.some((x) => (x.kind === "building_permit" || x.kind === "soil_extraction")
          && (!x.valid_to || new Date(x.valid_to) >= Date.now()));
        const rejected = (d.event.explanation_rejected || []).length;
        const caption = !nearby.length
          ? `No forest-use declaration, field parcel or permit covers it. That is why a person sees it.`
          : rejected
            ? `${N(listed.join(", "))} checked near the span, and the claim does not fit the change: ${esc(t.reason.replace(/^Not explained: /, ""))}.`
            : permit
              ? `${N(listed.join(", "))} checked near the span. A permit says the work is lawful, not that the operator agreed to it in its own right-of-way, so it never explains what is inside.`
              : `${N(listed.join(", "))} checked near the span; none covers what is there now. So a person looks.`;
        out.push({ title: "Why no register explains it", ms: 9000, caption,
          async enter(tok) {
            if (!(await show("event", tok, t.event_id))) return;
            const box = fq("#why");
            scrollFrameTo(box);
            spot(box, { frame: true, pad: 16 });
          } });

        const c = d.event.action_costs || {};
        const parts = [];
        if (c.wait_free && c.wait_free.delay_h != null) parts.push(`the next free look in ${N(hours(c.wait_free.delay_h), "teal")} at no cost`);
        else if (t.next_free_pass_at) parts.push(`the next free pass in ${N(`${hoursUntil(t.next_free_pass_at)} h`, "teal")} at no cost`);
        if (c.image) parts.push(`an ICEYE image in about ${N(hours(c.image.delay_h ?? 27))}`);
        if (c.visit) parts.push(`a crew${c.visit.delay_h != null ? ` in about ${N(hours(c.visit.delay_h))}` : ""}`);
        if (parts.length) {
          const said = parts.length > 1 ? `${parts.slice(0, -1).join(", ")} or ${parts[parts.length - 1]}` : parts[0];
          out.push({ title: "Free first, paid only if needed", ms: 6500,
            caption: `${said.charAt(0).toUpperCase()}${said.slice(1)}. A person decides; nothing is paid before that.`,
            async enter(tok) {
              if (!(await show("event", tok, t.event_id))) return;
              const section = fq("#options");
              scrollFrameTo(section);
              spot(section, { frame: true, pad: 10 });
              await wait(600);
              const options = [...(fdoc().querySelectorAll("#options .option") || [])].slice(0, 3);
              for (const opt of options) {
                if (!live(tok)) return;
                options.forEach((x) => x.classList.remove("ad-pick"));
                opt.classList.add("ad-pick");
                spot(opt, { frame: true, pad: 6 });
                await wait(1500);
              }
              if (!live(tok)) return;
              options.forEach((x) => x.classList.remove("ad-pick"));
              spot(section, { frame: true, pad: 8 });
            } });
        }
      }
    }

    if (D.verify && D.verify.checked != null) {
      out.push({ title: "Every decision is chained", ms: 7500,
        caption: `Every change and every decision is chained in a tamper-evident log: ${N(`${D.verify.checked} links`)} verified ${D.verify.ok ? "intact" : "with a break"}.`,
        async enter(tok) {
          const b = $("ledger");
          spot(b && !b.hidden ? b : null, { pad: 6 });
          await wait(900);
          if (live(tok) && b && !b.hidden) b.click();  // GET /log/verify: recomputes every link, writes nothing
        } });
    }

    if (D.back) {
      out.push({ title: "It comes back if it changes", ms: 8000,
        caption: `${N(D.back.span_id, "red")} was dismissed as nothing there, then the change began again: it is back in the queue, marked so.`,
        async enter(tok) {
          if (!(await show("event", tok, D.back.event_id))) return;
          const box = fq("#decision");
          scrollFrameTo(box);
          spot(box, { frame: true, pad: 8 });
        } });
    }

    out.push({ title: "Your turn", ms: 7000,
      caption: `Every free pass compared, the known explained away, ${N(plural(queued, "finding", "findings"), "red")} for a person. `
        + `Your turn: click any span, or press ${N("▶")} to watch again.`,
      async enter(tok) {
        await show("map", tok);
        spot(null);
        map().fitBounds(boundsOf(D.features), { padding: PAD(), duration: 1600, essential: true });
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
    if (m && m.getSource("ad-focus")) m.getSource("ad-focus").setData({ type: "FeatureCollection", features: [] });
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
    el.innerHTML = `<b>GridGuard, live</b> on Fingrid's two 110 kV lines. The 90-second tour plays by itself;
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
    tip.textContent = "Watch the 90-second tour again";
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
