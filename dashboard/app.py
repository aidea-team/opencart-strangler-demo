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

app = FastAPI(title="Warehouse routing dashboard")


def _conn():
    return pymysql.connect(cursorclass=pymysql.cursors.DictCursor, autocommit=True, **DB)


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
    return {"lines": tail_log()}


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
  <div class="hint">Reads only. Writes always double-write to both. The BC has no implementation until Block 5, so pushing this up breaks product pages on purpose.</div>
</div>
<table>
  <thead><tr><th>op</th><th>article</th><th>detail</th></tr></thead>
  <tbody id="log"><tr><td colspan="3" class="empty">waiting for traffic…</td></tr></tbody>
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
  return `<tr><td>${tag}</td><td>${line.article_id ?? ''}</td><td>${detail}</td></tr>`;
}

async function loadLog() {
  const r = await fetch('/api/log'); const d = await r.json();
  const lines = (d.lines || []).slice().reverse();
  logBody.innerHTML = lines.length ? lines.map(row).join('') : '<tr><td colspan="3" class="empty">waiting for traffic…</td></tr>';
}

loadPct();
loadLog();
setInterval(loadLog, 1500);
</script>
</body>
</html>
"""
