"""Warehouse routing dashboard (Lesson 6, Block 4).

An operator's view of the strangler seam: it renders the Warehouse wrapper's own
telemetry (system/storage/logs/warehouse.log) and owns the canary percentage knob
(oc_setting.warehouse_read_pct). No business logic — it never touches oc_product
or the BC's tables.

On every percentage change it flushes the OpenCart cache so the new routing is
visible on the next page view (the product page is cached otherwise).
"""
import glob
import json
import os

import pymysql
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

LOG_PATH = os.environ.get("WAREHOUSE_LOG", "/logs/warehouse.log")
CACHE_DIR = os.environ.get("OC_CACHE_DIR", "/cache")
DB = {
    "host": os.environ.get("MONOLITH_DB_HOST", "mysql"),
    "user": os.environ.get("MONOLITH_DB_USER", "root"),
    "password": os.environ.get("MONOLITH_DB_PASSWORD", "opencart"),
    "database": os.environ.get("MONOLITH_DB_NAME", "opencart"),
}
WH_DB = {
    "host": os.environ.get("WAREHOUSE_DB_HOST", "warehouse-db"),
    "user": os.environ.get("WAREHOUSE_DB_USER", "root"),
    "password": os.environ.get("WAREHOUSE_DB_PASSWORD", "warehouse"),
    "database": os.environ.get("WAREHOUSE_DB_NAME", "warehouse"),
}

app = FastAPI(title="Warehouse routing dashboard")


def _conn():
    return pymysql.connect(cursorclass=pymysql.cursors.DictCursor, autocommit=True, **DB)


def _wh_conn():
    return pymysql.connect(cursorclass=pymysql.cursors.DictCursor, autocommit=True, **WH_DB)


def get_pct() -> int:
    try:
        with _conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT `value` FROM `oc_setting` WHERE `key` = 'warehouse_read_pct' LIMIT 1")
            row = cur.fetchone()
            return max(0, min(100, int(row["value"]))) if row else 0
    except Exception:
        return 0


def set_pct(value: int) -> int:
    value = max(0, min(100, value))
    with _conn() as conn, conn.cursor() as cur:
        cur.execute("UPDATE `oc_setting` SET `value` = %s WHERE `key` = 'warehouse_read_pct'", (str(value),))
    # Flush the OpenCart cache so the new routing is visible on the next page view.
    for path in glob.glob(os.path.join(CACHE_DIR, "cache.*")):
        try:
            os.remove(path)
        except OSError:
            pass
    return value


def tail_log(limit: int = 100) -> list[dict]:
    lines: list[dict] = []
    try:
        with open(LOG_PATH, "r", encoding="utf-8") as handle:
            for raw in handle.readlines()[-limit:]:
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    lines.append(json.loads(raw))
                except json.JSONDecodeError:
                    continue
    except FileNotFoundError:
        pass
    return lines


def get_identity() -> dict:
    """Light identity check: compare base `quantity` per article across the two DBs.

    Not table/row counts (they lie across different schemas), not per-write checks
    (named, deliberately skipped) — just: for each article, does the monolith's
    quantity match the BC's?
    """
    try:
        with _conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT product_id AS id, quantity FROM oc_product")
            monolith = {r["id"]: int(r["quantity"]) for r in cur.fetchall()}
        with _wh_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT id, sku, quantity FROM articles")
            warehouse = {r["id"]: r for r in cur.fetchall()}
    except Exception as exc:
        return {"error": str(exc), "total": 0, "in_sync": 0, "drifted": []}

    drifted = []
    for article_id, row in sorted(warehouse.items()):
        bc = int(row["quantity"])
        mono = monolith.get(article_id)
        if mono != bc:
            drifted.append({"article_id": article_id, "sku": row["sku"], "monolith": mono, "bc": bc})
    total = len(warehouse)
    return {"total": total, "in_sync": total - len(drifted), "drifted": drifted}


class Pct(BaseModel):
    pct: int = Field(ge=0, le=100)


@app.get("/api/pct")
def api_get_pct() -> dict:
    return {"pct": get_pct()}


@app.put("/api/pct")
def api_put_pct(body: Pct) -> dict:
    return {"pct": set_pct(body.pct)}


@app.get("/api/log")
def api_log() -> dict:
    # The quantities are frozen into each line by the wrapper at event time; the
    # dashboard never recomputes them, so historical lines never change.
    return {"lines": tail_log()}


@app.get("/api/identity")
def api_identity() -> dict:
    return get_identity()


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return PAGE


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Warehouse routing</title>
<style>
  :root { font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif; }
  body { margin: 0; background: #0f1620; color: #e8eef5; }
  header { padding: 18px 24px; border-bottom: 1px solid #243140; }
  h1 { margin: 0; font-size: 18px; color: #67b0f4; font-weight: 600; }
  .sub { color: #8aa0b6; font-size: 13px; margin-top: 4px; }
  .knob { padding: 20px 24px; border-bottom: 1px solid #243140; display: flex; align-items: center; gap: 18px; }
  .knob input[type=range] { flex: 1; }
  .pct { font-size: 30px; font-weight: 700; min-width: 90px; color: #67b0f4; }
  .pct small { font-size: 13px; color: #8aa0b6; font-weight: 400; }
  .hint { color: #8aa0b6; font-size: 12px; max-width: 320px; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; font-family: 'Fira Code', monospace; }
  th, td { text-align: left; padding: 7px 24px; border-bottom: 1px solid #1b2530; }
  th { color: #8aa0b6; font-weight: 600; text-transform: uppercase; font-size: 11px; letter-spacing: .04em; }
  .tag { display: inline-block; padding: 1px 8px; border-radius: 10px; font-size: 11px; font-weight: 600; }
  .read { background: #1d2b3a; color: #9ec5ef; }
  .write { background: #2a2335; color: #c9b3e8; }
  .bc { color: #67b0f4; font-weight: 600; }
  .monolith { color: #8aa0b6; }
  .ok { color: #5ed29a; font-weight: 600; }
  .fail { color: #f08a7a; font-weight: 600; }
  .empty { padding: 40px 24px; color: #5b6b7c; }
  .identity { padding: 14px 24px; border-bottom: 1px solid #243140; display: flex; align-items: center; gap: 14px; font-size: 13px; }
  .badge { padding: 3px 12px; border-radius: 12px; font-weight: 700; font-size: 13px; }
  .synced { background: #16352a; color: #5ed29a; }
  .drift { background: #3a201c; color: #f08a7a; }
  .drift-list { font-family: 'Fira Code', monospace; color: #f0a08a; }
  .identity .hint { margin-left: auto; }
</style>
</head>
<body>
<header>
  <h1>Warehouse routing</h1>
  <div class="sub">The strangler seam, live: every stock read and write the monolith makes, and where it went.</div>
</header>
<div class="knob">
  <div class="pct"><span id="pctval">0</span>%<br><small>reads to the BC</small></div>
  <input type="range" id="slider" min="0" max="100" value="0">
  <div class="hint">Reads only. Writes always double-write to both. Higher = more product reads served by the BC.</div>
</div>
<div class="identity">
  <span id="idbadge" class="badge synced">checking…</span>
  <span id="iddrift" class="drift-list"></span>
  <span class="hint">identity check: quantity, per SKU, monolith vs BC</span>
</div>
<table>
  <thead><tr><th>op</th><th>article</th><th>detail</th><th>monolith</th><th>bc</th></tr></thead>
  <tbody id="log"><tr><td colspan="5" class="empty">waiting for traffic…</td></tr></tbody>
</table>
<script>
const slider = document.getElementById('slider');
const pctval = document.getElementById('pctval');
const logBody = document.getElementById('log');

async function loadPct() {
  const r = await fetch('/api/pct'); const d = await r.json();
  slider.value = d.pct; pctval.textContent = d.pct;
}
slider.addEventListener('input', () => { pctval.textContent = slider.value; });
slider.addEventListener('change', async () => {
  await fetch('/api/pct', {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({pct: parseInt(slider.value)})});
});

function row(line) {
  const op = line.op || '?';
  const tag = `<span class="tag ${op}">${op}</span>`;
  let detail = '';
  if (op === 'read') {
    const where = line.served_by === 'bc' ? '<span class="bc">BC</span>' : '<span class="monolith">monolith</span>';
    const res = line.result ? ` <span class="${line.result === 'ok' ? 'ok' : 'fail'}">${line.result}</span>` : '';
    const v = line.variant_id ? ` variant ${line.variant_id}` : '';
    detail = `served by ${where}${res} &middot; ${line.pct}%${v}`;
  } else if (op === 'write') {
    const m = `monolith <span class="${line.monolith === 'ok' ? 'ok' : 'fail'}">${line.monolith}</span>`;
    const b = `bc <span class="${line.bc === 'ok' ? 'ok' : 'fail'}">${line.bc}</span>`;
    detail = `${line.kind} &middot; ${m} &middot; ${b}`;
  }
  // Per-line quantity, frozen at event time by the wrapper (never recomputed):
  // a read shows the value it served (its side only); a write shows both sides.
  let mq = '', bq = '';
  if (op === 'read' && line.qty != null) {
    if (line.served_by === 'bc') bq = `<span class="bc">${line.qty}</span>`;
    else mq = `<span class="monolith">${line.qty}</span>`;
  } else if (op === 'write') {
    const same = line.monolith_qty != null && line.monolith_qty === line.bc_qty;
    const cls = same ? 'ok' : 'fail';
    mq = `<span class="${cls}">${line.monolith_qty ?? '–'}</span>`;
    bq = `<span class="${cls}">${line.bc_qty ?? '–'}</span>`;
  }
  return `<tr><td>${tag}</td><td>${line.article_id ?? ''}</td><td>${detail}</td><td>${mq}</td><td>${bq}</td></tr>`;
}

async function loadLog() {
  const r = await fetch('/api/log'); const d = await r.json();
  const lines = (d.lines || []).slice().reverse();
  logBody.innerHTML = lines.length ? lines.map(row).join('') : '<tr><td colspan="5" class="empty">waiting for traffic…</td></tr>';
}

const idbadge = document.getElementById('idbadge');
const iddrift = document.getElementById('iddrift');
async function loadIdentity() {
  const d = await (await fetch('/api/identity')).json();
  const drift = d.drifted || [];
  if (d.error) {
    idbadge.className = 'badge drift'; idbadge.textContent = 'identity: db error'; iddrift.textContent = '';
  } else if (drift.length === 0) {
    idbadge.className = 'badge synced'; idbadge.textContent = `${d.in_sync}/${d.total} in sync`; iddrift.textContent = '';
  } else {
    idbadge.className = 'badge drift'; idbadge.textContent = `${drift.length} drifted`;
    iddrift.textContent = drift.map(x => `${x.sku}: monolith ${x.monolith} ≠ bc ${x.bc}`).join('   ');
  }
}

loadPct();
loadLog();
loadIdentity();
setInterval(loadLog, 1500);
setInterval(loadIdentity, 2000);
</script>
</body>
</html>
"""
