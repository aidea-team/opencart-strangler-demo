"""The BC lifecycle back office.

One console for a fleet of bounded contexts. It polls each registered BC's
lifecycle endpoint (GET /_introspect) and renders a card per service: health,
version, deploy date, uptime, memory, throughput, a requests sparkline, and the
last stack traces. It holds no business logic and touches no database - it is
pure operational observability, the platform-team artifact that makes a growing
set of BCs governable. Contrast with the routing dashboard (:8050), which is
about the strangler seam's behaviour, not the services' health.
"""
from collections import defaultdict, deque

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from app import registry

app = FastAPI(title="BC back office")

# A short in-memory window of requests_total per service, for the sparkline.
_history: "defaultdict[str, deque]" = defaultdict(lambda: deque(maxlen=30))


@app.get("/api/services")
async def api_services() -> dict:
    services = await registry.gather(registry.registry())
    for svc in services:
        if isinstance(svc.get("requests_total"), int):
            _history[svc["service"]].append(svc["requests_total"])
        svc["history"] = list(_history[svc["service"]])
    return {"services": services}


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return PAGE


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>BC back office</title>
<style>
  :root { font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif; }
  body { margin: 0; background: #0f1620; color: #e8eef5; }
  header { padding: 18px 24px; border-bottom: 1px solid #243140; }
  h1 { margin: 0; font-size: 18px; color: #67b0f4; font-weight: 600; }
  .sub { color: #8aa0b6; font-size: 13px; margin-top: 4px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(360px, 1fr)); gap: 18px; padding: 24px; }
  .card { background: #131c28; border: 1px solid #243140; border-radius: 10px; padding: 18px; }
  .card.down { opacity: .85; border-color: #4a2723; }
  .chead { display: flex; align-items: center; gap: 10px; }
  .name { font-size: 16px; font-weight: 700; color: #e8eef5; }
  .ver { font-family: 'Fira Code', monospace; font-size: 12px; color: #8aa0b6; }
  .badge { margin-left: auto; padding: 2px 11px; border-radius: 12px; font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: .04em; }
  .ok { background: #16352a; color: #5ed29a; }
  .degraded { background: #3a3320; color: #e9c46a; }
  .down { background: #3a201c; color: #f08a7a; }
  .metrics { display: grid; grid-template-columns: 1fr 1fr; gap: 10px 18px; margin-top: 16px; }
  .metric .k { color: #8aa0b6; font-size: 11px; text-transform: uppercase; letter-spacing: .04em; }
  .metric .v { font-family: 'Fira Code', monospace; font-size: 15px; color: #cfe0f0; margin-top: 2px; }
  .bar { height: 5px; background: #1b2530; border-radius: 3px; margin-top: 5px; overflow: hidden; }
  .bar > span { display: block; height: 100%; background: #67b0f4; }
  .spark { margin-top: 16px; }
  .spark .k { color: #8aa0b6; font-size: 11px; text-transform: uppercase; letter-spacing: .04em; }
  svg { display: block; margin-top: 6px; }
  .errs { margin-top: 14px; border-top: 1px solid #1b2530; padding-top: 12px; }
  .errs .k { color: #8aa0b6; font-size: 11px; text-transform: uppercase; letter-spacing: .04em; }
  .err { margin-top: 8px; font-family: 'Fira Code', monospace; font-size: 12px; }
  .err summary { cursor: pointer; color: #f0a08a; list-style: none; }
  .err summary::-webkit-details-marker { display: none; }
  .err .at { color: #5b6b7c; }
  .err pre { background: #0b1118; border: 1px solid #1b2530; border-radius: 6px; padding: 10px; margin: 8px 0 0; color: #d6deeb; overflow-x: auto; font-size: 11px; }
  .clean { color: #5ed29a; font-size: 12px; margin-top: 8px; font-family: 'Fira Code', monospace; }
  .empty { padding: 40px 24px; color: #5b6b7c; }
</style>
</head>
<body>
<header>
  <h1>BC back office</h1>
  <div class="sub">One console, every bounded context's lifecycle. Operational only: health, version, uptime, memory, throughput, errors. No business data.</div>
</header>
<div class="grid" id="grid"><div class="empty">polling the fleet…</div></div>
<script>
function fmtUptime(s) {
  if (s == null) return '–';
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
  if (d) return `${d}d ${h}h`;
  if (h) return `${h}h ${m}m`;
  return `${m}m`;
}
function fmtDate(iso) {
  if (!iso) return '–';
  return iso.replace('T', ' ').replace(/(\\+.*|Z)$/, '');
}
function sparkline(history) {
  const n = history.length;
  if (n < 2) return '<svg width="300" height="40"></svg>';
  // Per-interval deltas (requests since the last poll) make the line lively
  // even though requests_total only ever climbs.
  const d = [];
  for (let i = 1; i < n; i++) d.push(Math.max(0, history[i] - history[i - 1]));
  const max = Math.max(1, ...d), W = 300, H = 40;
  const pts = d.map((v, i) => `${(i / (d.length - 1)) * W},${H - (v / max) * (H - 4) - 2}`).join(' ');
  return `<svg width="${W}" height="${H}"><polyline fill="none" stroke="#67b0f4" stroke-width="2" points="${pts}"/></svg>`;
}
function errBlock(svc) {
  const errs = svc.recent_errors || [];
  if (svc.status === 'down') return `<div class="clean">unreachable: ${svc.error || 'no response'}</div>`;
  if (!errs.length) return '<div class="clean">no recent errors</div>';
  return errs.map(e => `
    <details class="err">
      <summary>${e.type} &middot; <span class="at">${e.path} &middot; ${fmtDate(e.at)}</span></summary>
      ${e.trace ? `<pre>${e.trace.replace(/</g, '&lt;')}</pre>` : ''}
    </details>`).join('');
}
function card(svc) {
  const status = (svc.status || 'down').toLowerCase();
  const ram = svc.ram_mb != null ? `${svc.ram_mb} MB` : '–';
  const ramPct = svc.ram_mb != null ? Math.min(100, (svc.ram_mb / 512) * 100) : 0;
  return `
  <div class="card ${status === 'down' ? 'down' : ''}">
    <div class="chead">
      <span class="name">${svc.service || '?'}</span>
      <span class="ver">${svc.version ? 'v' + svc.version : ''}</span>
      <span class="badge ${status}">${status}</span>
    </div>
    <div class="metrics">
      <div class="metric"><div class="k">deployed</div><div class="v">${fmtDate(svc.deployed_at)}</div></div>
      <div class="metric"><div class="k">uptime</div><div class="v">${fmtUptime(svc.uptime_seconds)}</div></div>
      <div class="metric"><div class="k">requests</div><div class="v">${svc.requests_total ?? '–'}</div></div>
      <div class="metric"><div class="k">errors</div><div class="v">${svc.errors_total ?? '–'}</div></div>
      <div class="metric" style="grid-column: 1 / 3;"><div class="k">memory (rss)</div><div class="v">${ram}</div><div class="bar"><span style="width:${ramPct}%"></span></div></div>
    </div>
    <div class="spark"><div class="k">requests / interval</div>${sparkline(svc.history || [])}</div>
    <div class="errs"><div class="k">recent errors</div>${errBlock(svc)}</div>
  </div>`;
}
async function load() {
  try {
    const d = await (await fetch('/api/services')).json();
    const svcs = d.services || [];
    document.getElementById('grid').innerHTML = svcs.length ? svcs.map(card).join('') : '<div class="empty">no services registered</div>';
  } catch (e) { /* keep the last render on a transient blip */ }
}
load();
setInterval(load, 3000);
</script>
</body>
</html>
"""
