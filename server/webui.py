"""Renders the built-in WebUI as a single self-contained HTML string.

The page is served from memory (no static files to ship), talks to the
API with the user-supplied key, and includes: a translator playground,
language detection, batch mode, a live health dashboard and a curl
snippet generator. Fully responsive, no external assets.
"""

from __future__ import annotations

_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>gtrans — Translation API</title>
<style>
:root {
  --bg: #0b0f17; --bg2: #111827; --card: #151d2c; --card2: #1a2438;
  --border: #26324a; --text: #e7ecf5; --muted: #8b98ad; --accent: #4f8cff;
  --accent2: #7c5cff; --ok: #2ecc8f; --warn: #f5a623; --err: #ff5c7a;
  --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}
* { box-sizing: border-box; margin: 0; padding: 0; }
html { -webkit-text-size-adjust: 100%; }
body {
  font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  background: radial-gradient(1200px 600px at 80% -10%, #1b2740 0%, var(--bg) 55%);
  color: var(--text); min-height: 100vh; line-height: 1.5;
}
.wrap { max-width: 1080px; margin: 0 auto; padding: clamp(16px, 3vw, 32px); }
header { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: space-between; margin-bottom: 24px; }
.brand { display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; }
.brand h1 { font-size: clamp(1.4rem, 4vw, 2rem); font-weight: 800; letter-spacing: -0.02em; }
.brand h1 span { background: linear-gradient(90deg, var(--accent), var(--accent2)); -webkit-background-clip: text; background-clip: text; color: transparent; }
.brand small { color: var(--muted); font-family: var(--mono); font-size: .75rem; }
.badge { font-size: .7rem; padding: 3px 10px; border-radius: 999px; border: 1px solid var(--border); color: var(--muted); font-family: var(--mono); }
.badge.ok { color: var(--ok); border-color: var(--ok); }
.badge.err { color: var(--err); border-color: var(--err); }

.keybar { display: flex; gap: 8px; flex-wrap: wrap; }
.keybar input {
  background: var(--card); border: 1px solid var(--border); color: var(--text);
  padding: 8px 12px; border-radius: 10px; font-family: var(--mono); font-size: .85rem;
  width: min(240px, 60vw);
}
.keybar input:focus { outline: 2px solid var(--accent); outline-offset: -1px; }

nav.tabs { display: flex; gap: 6px; margin-bottom: 18px; flex-wrap: wrap; }
nav.tabs button {
  background: transparent; border: 1px solid var(--border); color: var(--muted);
  padding: 8px 16px; border-radius: 10px; cursor: pointer; font-size: .9rem; font-weight: 600;
}
nav.tabs button.active { background: linear-gradient(90deg, rgba(79,140,255,.18), rgba(124,92,255,.18)); color: var(--text); border-color: var(--accent); }

.card { background: var(--card); border: 1px solid var(--border); border-radius: 16px; padding: clamp(14px, 2.5vw, 22px); margin-bottom: 16px; }
.card h2 { font-size: 1.05rem; margin-bottom: 12px; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.card h2 .sub { font-weight: 400; color: var(--muted); font-size: .78rem; }

.row { display: grid; gap: 12px; grid-template-columns: 1fr 1fr; }
@media (max-width: 720px) { .row { grid-template-columns: 1fr; } }
label { display: block; font-size: .78rem; color: var(--muted); margin-bottom: 6px; font-weight: 600; }
select, textarea, input[type=text] {
  width: 100%; background: var(--bg2); border: 1px solid var(--border); color: var(--text);
  border-radius: 10px; padding: 10px 12px; font-size: .95rem; font-family: inherit;
}
textarea { min-height: 140px; resize: vertical; font-family: var(--mono); font-size: .88rem; }
textarea:focus, select:focus, input:focus { outline: 2px solid var(--accent); outline-offset: -1px; }
.langrow { display: grid; grid-template-columns: 1fr auto 1fr; gap: 10px; align-items: end; }
@media (max-width: 720px) { .langrow { grid-template-columns: 1fr; } }
.swap { background: var(--card2); border: 1px solid var(--border); color: var(--muted); border-radius: 10px; padding: 10px 12px; cursor: pointer; font-size: 1rem; }
.swap:hover { color: var(--text); border-color: var(--accent); }

.actions { display: flex; gap: 10px; margin-top: 14px; flex-wrap: wrap; }
button.primary {
  background: linear-gradient(90deg, var(--accent), var(--accent2)); color: #fff; border: 0;
  padding: 11px 22px; border-radius: 10px; font-weight: 700; cursor: pointer; font-size: .95rem;
}
button.primary:disabled { opacity: .55; cursor: wait; }
button.ghost { background: transparent; border: 1px solid var(--border); color: var(--muted); padding: 11px 18px; border-radius: 10px; cursor: pointer; font-size: .9rem; }
button.ghost:hover { color: var(--text); border-color: var(--accent); }

.output { background: var(--bg2); border: 1px solid var(--border); border-radius: 10px; padding: 12px; min-height: 140px; white-space: pre-wrap; word-break: break-word; font-family: var(--mono); font-size: .88rem; }
.meta { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px; }
.chip { font-size: .7rem; font-family: var(--mono); padding: 3px 10px; border-radius: 999px; border: 1px solid var(--border); color: var(--muted); }
.chip.ok { color: var(--ok); border-color: var(--ok); }
.chip.accent { color: var(--accent); border-color: var(--accent); }
.pron { color: var(--warn); font-style: italic; margin-top: 8px; font-size: .85rem; }

.errbox { background: rgba(255,92,122,.08); border: 1px solid var(--err); color: #ffb3c2; border-radius: 10px; padding: 12px; font-family: var(--mono); font-size: .82rem; white-space: pre-wrap; word-break: break-word; }

pre.curl { background: var(--bg2); border: 1px solid var(--border); border-radius: 10px; padding: 12px; overflow-x: auto; font-family: var(--mono); font-size: .78rem; color: #9fd0ff; }
.statgrid { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px; }
.stat { background: var(--bg2); border: 1px solid var(--border); border-radius: 12px; padding: 12px; }
.stat .k { font-size: .68rem; color: var(--muted); text-transform: uppercase; letter-spacing: .06em; }
.stat .v { font-size: 1.25rem; font-weight: 800; font-family: var(--mono); margin-top: 2px; }
.engines { margin-top: 12px; display: grid; gap: 8px; }
.engine { display: flex; justify-content: space-between; gap: 8px; flex-wrap: wrap; background: var(--bg2); border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; font-family: var(--mono); font-size: .78rem; }
.engine .name { font-weight: 700; color: var(--text); }
table.kv { width: 100%; border-collapse: collapse; font-size: .8rem; }
table.kv td { border-bottom: 1px solid var(--border); padding: 6px 8px; }
table.kv td:first-child { color: var(--muted); font-family: var(--mono); width: 40%; }
.hidden { display: none; }
footer { text-align: center; color: var(--muted); font-size: .75rem; padding: 24px 0 8px; }
footer a { color: var(--accent); text-decoration: none; }
.searchbox { margin-bottom: 10px; }
.toast { position: fixed; bottom: 18px; right: 18px; background: var(--card2); border: 1px solid var(--accent); color: var(--text); padding: 10px 16px; border-radius: 10px; font-size: .82rem; opacity: 0; pointer-events: none; transition: opacity .25s; }
.toast.show { opacity: 1; }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div class="brand">
      <h1>g<span>trans</span></h1>
      <small>self-healing translation API</small>
      <span class="badge" id="healthBadge">checking…</span>
    </div>
    <div class="keybar">
      <input type="password" id="apiKey" placeholder="API key" autocomplete="off" spellcheck="false">
      <span class="badge" id="authBadge" title="Stored locally in your browser only">key: local</span>
    </div>
  </header>

  <nav class="tabs">
    <button data-tab="translate" class="active">Translate</button>
    <button data-tab="detect">Detect</button>
    <button data-tab="batch">Batch</button>
    <button data-tab="health">Health</button>
    <button data-tab="api">API / curl</button>
  </nav>

  <!-- TRANSLATE -->
  <section id="tab-translate" class="tabpane">
    <div class="card">
      <h2>Translator <span class="sub">any length · auto language detection · pronunciation</span></h2>
      <div class="langrow">
        <div>
          <label for="srcLang">Source language</label>
          <select id="srcLang"></select>
        </div>
        <button class="swap" id="swapBtn" title="Swap languages">⇄</button>
        <div>
          <label for="destLang">Target language</label>
          <select id="destLang"></select>
        </div>
      </div>
      <div class="row" style="margin-top:12px">
        <div>
          <label for="srcText">Text</label>
          <textarea id="srcText" placeholder="Type or paste anything…"></textarea>
        </div>
        <div>
          <label for="outText">Translation</label>
          <textarea id="outText" readonly placeholder="Translation appears here…"></textarea>
        </div>
      </div>
      <div id="pronLine" class="pron hidden"></div>
      <div class="meta" id="trMeta"></div>
      <div class="actions">
        <button class="primary" id="goBtn">Translate</button>
        <button class="ghost" id="copyBtn">Copy result</button>
        <button class="ghost" id="clearBtn">Clear</button>
      </div>
      <div id="trErr" style="margin-top:10px"></div>
    </div>
  </section>

  <!-- DETECT -->
  <section id="tab-detect" class="tabpane hidden">
    <div class="card">
      <h2>Language detection <span class="sub">which language is this?</span></h2>
      <label for="detText">Text</label>
      <textarea id="detText" placeholder="Paste text to identify its language…"></textarea>
      <div class="actions">
        <button class="primary" id="detBtn">Detect language</button>
      </div>
      <div id="detOut" style="margin-top:12px"></div>
    </div>
  </section>

  <!-- BATCH -->
  <section id="tab-batch" class="tabpane hidden">
    <div class="card">
      <h2>Batch translation <span class="sub">one line per item, max 500</span></h2>
      <div class="langrow" style="grid-template-columns: 1fr">
        <div>
          <label for="batchDest">Target language</label>
          <select id="batchDest"></select>
        </div>
      </div>
      <div class="row" style="margin-top:12px">
        <div>
          <label for="batchIn">Input (one item per line)</label>
          <textarea id="batchIn" placeholder="hello&#10;goodbye&#10;thank you"></textarea>
        </div>
        <div>
          <label for="batchOut">Results</label>
          <textarea id="batchOut" readonly></textarea>
        </div>
      </div>
      <div class="actions">
        <button class="primary" id="batchBtn">Translate batch</button>
      </div>
      <div id="batchErr" style="margin-top:10px"></div>
    </div>
  </section>

  <!-- HEALTH -->
  <section id="tab-health" class="tabpane hidden">
    <div class="card">
      <h2>System health <span class="sub">live engine pool status · auto-refreshes every 5s</span></h2>
      <div class="statgrid" id="statGrid"></div>
      <div class="engines" id="engineList"></div>
      <div class="actions"><button class="ghost" id="refreshHealth">Refresh now</button></div>
    </div>
  </section>

  <!-- API -->
  <section id="tab-api" class="tabpane hidden">
    <div class="card">
      <h2>Use as API <span class="sub">base URL = this page's origin</span></h2>
      <table class="kv">
        <tr><td>POST /v1/translate</td><td>{"text": "...", "src": "auto", "dest": "es"}</td></tr>
        <tr><td>GET&nbsp; /v1/translate</td><td>?text=...&amp;src=auto&amp;dest=es</td></tr>
        <tr><td>POST /v1/translate/batch</td><td>{"texts": ["a", "b"], "dest": "es"}</td></tr>
        <tr><td>POST /v1/detect</td><td>{"text": "..."}</td></tr>
        <tr><td>GET&nbsp; /v1/languages</td><td>language table (no auth)</td></tr>
        <tr><td>GET&nbsp; /v1/health</td><td>engine health (no auth)</td></tr>
      </table>
      <p style="color:var(--muted);font-size:.8rem;margin:12px 0 8px">
        Authenticate with <code style="color:var(--accent)">X-API-Key: &lt;your key&gt;</code>,
        <code style="color:var(--accent)">Authorization: Bearer &lt;key&gt;</code> or
        <code style="color:var(--accent)">?api_key=&lt;key&gt;</code>.
      </p>
      <pre class="curl" id="curlSnippet"></pre>
      <div class="actions"><button class="ghost" id="copyCurl">Copy curl</button></div>
    </div>
  </section>

  <footer>gtrans · a modern rewrite of py-googletrans · multi-channel · self-healing · <a href="/docs" target="_blank" rel="noopener">OpenAPI docs</a></footer>
</div>
<div class="toast" id="toast"></div>

<script>
"use strict";
const $ = (id) => document.getElementById(id);
const LANGS = [];
let LANG_MAP = {};

// ---------- init ----------
async function init() {
  const saved = localStorage.getItem("gtrans_key");
  if (saved) $("apiKey").value = saved;
  $("apiKey").addEventListener("change", () => {
    localStorage.setItem("gtrans_key", $("apiKey").value);
    toast("API key saved locally");
    pingHealth();
  });

  try {
    const r = await fetch("/v1/languages");
    const j = await r.json();
    LANG_MAP = j.languages;
    for (const [code, name] of Object.entries(LANG_MAP)) LANGS.push([code, name]);
    LANGS.sort((a, b) => a[1].localeCompare(b[1]));
    fillSelect($("srcLang"), [["auto", "Detect language"]].concat(LANGS), "auto");
    fillSelect($("destLang"), LANGS, "en");
    fillSelect($("batchDest"), LANGS, "en");
  } catch (e) {
    fillSelect($("srcLang"), [["auto", "auto"], ["en", "en"]], "auto");
    fillSelect($("destLang"), [["en", "en"], ["es", "es"]], "en");
    fillSelect($("batchDest"), [["en", "en"]], "en");
  }

  // tabs
  document.querySelectorAll("nav.tabs button").forEach(btn => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("nav.tabs button").forEach(b => b.classList.remove("active"));
      document.querySelectorAll(".tabpane").forEach(p => p.classList.add("hidden"));
      btn.classList.add("active");
      $("tab-" + btn.dataset.tab).classList.remove("hidden");
      if (btn.dataset.tab === "health") refreshHealth();
      if (btn.dataset.tab === "api") renderCurl();
    });
  });

  $("goBtn").addEventListener("click", doTranslate);
  $("srcText").addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") doTranslate();
  });
  $("swapBtn").addEventListener("click", swapLangs);
  $("copyBtn").addEventListener("click", () => copyText($("outText").value, "Result copied"));
  $("clearBtn").addEventListener("click", () => { $("srcText").value = ""; $("outText").value = ""; $("trMeta").innerHTML = ""; $("pronLine").classList.add("hidden"); });
  $("detBtn").addEventListener("click", doDetect);
  $("batchBtn").addEventListener("click", doBatch);
  $("refreshHealth").addEventListener("click", refreshHealth);
  $("copyCurl").addEventListener("click", () => copyText($("curlSnippet").textContent, "curl copied"));

  renderCurl();
  pingHealth();
  setInterval(() => { if (!$("tab-health").classList.contains("hidden")) refreshHealth(); }, 5000);
  setInterval(pingHealth, 30000);
}

function fillSelect(sel, options, defaultValue) {
  sel.innerHTML = "";
  for (const [code, name] of options) {
    const o = document.createElement("option");
    o.value = code; o.textContent = name.charAt(0).toUpperCase() + name.slice(1);
    sel.appendChild(o);
  }
  sel.value = defaultValue;
}

function swapLangs() {
  const s = $("srcLang").value, d = $("destLang").value;
  if (s !== "auto") { $("srcLang").value = d; $("destLang").value = s; }
  const t = $("srcText").value;
  if (t && $("outText").value) { $("srcText").value = $("outText").value; $("outText").value = t; }
}

function authHeaders() {
  const key = $("apiKey").value.trim();
  return key ? { "X-API-Key": key, "Content-Type": "application/json" } : { "Content-Type": "application/json" };
}

async function api(path, opts) {
  const r = await fetch(path, Object.assign({ headers: authHeaders() }, opts));
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(body.detail || ("HTTP " + r.status));
  return body;
}

// ---------- translate ----------
async function doTranslate() {
  const text = $("srcText").value;
  if (!text.trim()) return;
  const btn = $("goBtn"); btn.disabled = true; btn.textContent = "Translating…";
  $("trErr").innerHTML = ""; $("trMeta").innerHTML = "";
  try {
    const j = await api("/v1/translate", {
      method: "POST",
      body: JSON.stringify({ text, src: $("srcLang").value, dest: $("destLang").value })
    });
    $("outText").value = j.text;
    const meta = [];
    meta.push(chip("src", j.src)); meta.push(chip("dest", j.dest));
    if (j.pronunciation) { meta.push(chip("pron", "yes")); $("pronLine").textContent = "🔊 " + j.pronunciation; $("pronLine").classList.remove("hidden"); }
    else $("pronLine").classList.add("hidden");
    if (j.cached) meta.push(chip("cached", "cache"));
    if (j.chunks > 1) meta.push(chip(j.chunks + " chunks", "chunked"));
    if (j.engine) meta.push(chip(j.engine, "accent"));
    $("trMeta").innerHTML = meta.join(" ");
  } catch (e) {
    $("trErr").innerHTML = '<div class="errbox">' + esc(e.message) + "</div>";
  } finally {
    btn.disabled = false; btn.textContent = "Translate";
  }
}

// ---------- detect ----------
async function doDetect() {
  const text = $("detText").value;
  if (!text.trim()) return;
  $("detOut").innerHTML = "";
  try {
    const j = await api("/v1/detect", { method: "POST", body: JSON.stringify({ text }) });
    const name = LANG_MAP[j.lang] || j.lang;
    $("detOut").innerHTML =
      '<div class="meta">' + chip(j.lang, "accent") + chip(name) + chip("confidence " + (j.confidence != null ? (100 * j.confidence).toFixed(0) + "%" : "n/a"), "ok") + "</div>";
  } catch (e) {
    $("detOut").innerHTML = '<div class="errbox">' + esc(e.message) + "</div>";
  }
}

// ---------- batch ----------
async function doBatch() {
  const lines = $("batchIn").value.split("\n").map(s => s.trim()).filter(Boolean);
  if (!lines.length) return;
  const btn = $("batchBtn"); btn.disabled = true; btn.textContent = "Translating…";
  $("batchErr").innerHTML = "";
  try {
    const j = await api("/v1/translate/batch", {
      method: "POST",
      body: JSON.stringify({ texts: lines, dest: $("batchDest").value, src: "auto" })
    });
    $("batchOut").value = j.results.map(r => r.text).join("\n");
  } catch (e) {
    $("batchErr").innerHTML = '<div class="errbox">' + esc(e.message) + "</div>";
  } finally {
    btn.disabled = false; btn.textContent = "Translate batch";
  }
}

// ---------- health ----------
async function pingHealth() {
  try {
    const j = await (await fetch("/v1/health")).json();
    const ok = j.status === "healthy";
    const b = $("healthBadge");
    b.textContent = ok ? "● healthy" : "● degraded";
    b.className = "badge " + (ok ? "ok" : "err");
  } catch {
    $("healthBadge").textContent = "● offline";
    $("healthBadge").className = "badge err";
  }
}

async function refreshHealth() {
  try {
    const j = await (await fetch("/v1/health")).json();
    const stats = [
      ["status", j.status],
      ["version", j.version],
      ["uptime", fmtDur(j.uptime_seconds)],
      ["translations", j.total_translations],
      ["detections", j.total_detections],
      ["cache hits", j.total_cache_hits],
      ["requests", j.metrics ? j.metrics.requests_total : "n/a"],
      ["errors", j.metrics ? j.metrics.requests_error : "n/a"],
    ];
    $("statGrid").innerHTML = stats.map(([k, v]) => '<div class="stat"><div class="k">' + k + '</div><div class="v">' + esc(String(v)) + "</div></div>").join("");
    $("engineList").innerHTML = j.engines.map(e => {
      const s = e.breaker.state;
      const col = s === "closed" ? "ok" : (s === "half-open" ? "warn" : "err");
      return '<div class="engine"><span class="name">' + esc(e.name) + '</span>' +
        '<span>breaker: <span style="color:var(--' + col + ')">' + s + "</span></span>" +
        "<span>requests: " + e.requests + "</span><span>blocks: " + e.block_pages + "</span></div>";
    }).join("");
  } catch (e) {
    $("statGrid").innerHTML = '<div class="errbox">' + esc(e.message) + "</div>";
  }
}

// ---------- curl ----------
function renderCurl() {
  const key = $("apiKey").value.trim() || "YOUR_API_KEY";
  const origin = location.origin;
  $("curlSnippet").textContent =
    "# translate\n" +
    "curl -X POST " + origin + "/v1/translate \\\n" +
    "  -H 'Content-Type: application/json' \\\n" +
    "  -H 'X-API-Key: " + key + "' \\\n" +
    "  -d '{\"text\": \"Hello, world!\", \"src\": \"auto\", \"dest\": \"es\"}'\n\n" +
    "# batch (up to 500 texts)\n" +
    "curl -X POST " + origin + "/v1/translate/batch \\\n" +
    "  -H 'Content-Type: application/json' \\\n" +
    "  -H 'X-API-Key: " + key + "' \\\n" +
    "  -d '{\"texts\": [\"hello\", \"goodbye\"], \"dest\": \"fr\"}'\n\n" +
    "# detect\n" +
    "curl -X POST " + origin + "/v1/detect \\\n" +
    "  -H 'Content-Type: application/json' \\\n" +
    "  -H 'X-API-Key: " + key + "' \\\n" +
    "  -d '{\"text\": \"Guten Tag\"}'\n\n" +
    "# health (no auth)\n" +
    "curl " + origin + "/v1/health";
}

// ---------- helpers ----------
function chip(text, cls) { return '<span class="chip ' + (cls || "") + "'>" + esc(text) + "</span>"; }
function esc(s) { return String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }
function fmtDur(sec) {
  sec = Math.max(0, Math.floor(sec || 0));
  const d = Math.floor(sec / 86400), h = Math.floor(sec % 86400 / 3600), m = Math.floor(sec % 3600 / 60);
  return d ? d + "d " + h + "h" : h ? h + "h " + m + "m" : m + "m " + (sec % 60) + "s";
}
async function copyText(text, msg) {
  try { await navigator.clipboard.writeText(text); toast(msg || "Copied"); }
  catch { toast("Copy failed — select manually"); }
}
let toastTimer;
function toast(msg) {
  const t = $("toast"); t.textContent = msg; t.classList.add("show");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove("show"), 1800);
}

init();
</script>
</body>
</html>
"""


def render_webui() -> str:
    return _TEMPLATE
