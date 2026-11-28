// The version on every screen (decision T46): under the GridGuard name, the code this stack was built from
// (GG_VERSION from scripts/gg-version, through config.js) and the engine run that wrote the data (GET /health
// `engine`). Two people looking at two screens see at a glance whether they see the same code and the same data.
// A version that cannot be told (unknown, uncommitted changes, no engine run, the API built from other code) is
// shown in the alert colour, never as a clean one.
(function () {
  const cfg = window.GRIDGUARD_CONFIG || {};
  const API_URL = cfg.apiUrl || "http://localhost:8000";
  const code = cfg.version || "unknown";
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const unclear = (v) => !v || v === "unknown" || /-dirty$/.test(v);
  const when = (iso) => {
    const d = new Date(iso);
    const two = (n) => String(n).padStart(2, "0");
    return `${d.getDate()}.${d.getMonth() + 1}. ${two(d.getHours())}:${two(d.getMinutes())}`;
  };

  function paint(health) {
    const engine = health && health.engine;
    const apiVersion = health && health.version;
    const codeWarn = unclear(code) || (apiVersion && apiVersion !== code);
    const dataText = engine ? `data ${engine.version} · ${when(engine.finished_at)}` : health ? "data: no engine run logged" : "data …";
    const dataWarn = health && (!engine || unclear(engine.version));
    const title = [
      `Code: ${code}${apiVersion && apiVersion !== code ? ` (the API runs ${apiVersion})` : ""}`,
      engine ? `Data: written by ${engine.command} on ${engine.version}, finished ${new Date(engine.finished_at).toLocaleString("en-GB")}`
        : "Data: the engine has logged no gg-events run in this database",
      "Two screens show the same when both lines match. Red: the version cannot be told.",
    ].join("\n");
    for (const el of document.querySelectorAll("[data-gg-version]")) {
      el.innerHTML = `<span class="${codeWarn ? "warn" : ""}">${esc(code)}</span><span class="${dataWarn ? "warn" : ""}">${esc(dataText)}</span>`;
      el.title = title;
    }
  }

  async function refresh() {
    try {
      const res = await fetch(`${API_URL}/health`, { signal: AbortSignal.timeout(8000) });
      paint(res.ok ? await res.json() : null);
    } catch {
      paint(null);
    }
  }

  paint(null);
  refresh();
  setInterval(refresh, 60000);
})();
