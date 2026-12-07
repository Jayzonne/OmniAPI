"""Serveur OmniAPI : tableau de bord (local) + API publique (protégée par clé)."""

import csv
import io
import logging
import socket
import threading
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse

from . import __version__
from .core import db, runner, security
from .core.loader import LOAD_ERRORS, PLUGINS, load_all
from .core.plugin_base import METRICS, PluginError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s")
log = logging.getLogger("omniapi")

PORT = 8765
DASHBOARD = Path(__file__).parent / "dashboard" / "index.html"
_stop = threading.Event()


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


@asynccontextmanager
async def lifespan(app):
    db.conn()
    load_all()
    for pid, p in PLUGINS.items():
        db.plugin_row(pid, p.default_interval_minutes)
    if not security.list_keys():
        security.new_key("Clé par défaut")
    runner.BASE_URL["value"] = f"http://localhost:{PORT}"
    t = threading.Thread(target=runner.scheduler_loop, args=(_stop,), daemon=True)
    t.start()
    yield
    _stop.set()


app = FastAPI(title="OmniAPI", version=__version__, lifespan=lifespan,
              description="Tes données de santé et de nutrition, réunies dans une seule API.")


# =====================================================================
#  Tableau de bord (accessible uniquement depuis le PC)
# =====================================================================

@app.get("/", include_in_schema=False)
def home(request: Request):
    security.local_only(request)
    return FileResponse(DASHBOARD)


admin = Depends(security.local_only)


def _plugin_view(pid):
    p = PLUGINS[pid]
    row = db.plugin_row(pid, p.default_interval_minutes)
    ctx = runner.context(pid)
    try:
        st = p.status(ctx)
    except Exception as e:
        st = {"connected": False, "detail": str(e)}
    cfg = {}
    for f in p.fields:
        v = row["config"].get(f.key, "")
        cfg[f.key] = ("••••••" + str(v)[-4:]) if (f.secret and v) else v
    counts = db.q("SELECT COUNT(*) n, MAX(day) last FROM records WHERE plugin=?", (pid,))[0]
    d = p.describe()
    d.update({
        "enabled": bool(row["enabled"]), "interval_minutes": row["interval_minutes"],
        "lookback_days": row["lookback_days"], "config": cfg, "status": st,
        "last_run": row["last_run"], "last_status": row["last_status"], "last_message": row["last_message"],
        "records": counts["n"], "last_day": counts["last"],
    })
    if p.mode == "push":
        d["ingest_path"] = f"/api/v1/ingest/{pid}"
    return d


@app.get("/admin/overview", dependencies=[admin])
def overview():
    ip = lan_ip()
    return {
        "version": __version__,
        "local_url": f"http://localhost:{PORT}",
        "lan_url": f"http://{ip}:{PORT}",
        "plugins": [_plugin_view(pid) for pid in runner.priority()],
        "load_errors": LOAD_ERRORS,
        "priority": runner.priority(),
        "metrics": {k: {"label": v[0], "unit": v[1]} for k, v in METRICS.items()},
    }


@app.post("/admin/plugins/{pid}/config", dependencies=[admin])
async def save_config(pid: str, request: Request):
    if pid not in PLUGINS:
        raise HTTPException(404)
    p = PLUGINS[pid]
    body = await request.json()
    row = db.plugin_row(pid, p.default_interval_minutes)
    cfg = row["config"]
    for f in p.fields:
        if f.key in body.get("config", {}):
            val = str(body["config"][f.key]).strip()
            if f.secret and val.startswith("••••••"):
                continue  # valeur masquée non modifiée
            cfg[f.key] = val
    fields = {"config": cfg}
    if "enabled" in body:
        fields["enabled"] = 1 if body["enabled"] else 0
    if body.get("interval_minutes"):
        fields["interval_minutes"] = max(5, int(body["interval_minutes"]))
    if body.get("lookback_days"):
        fields["lookback_days"] = max(1, min(90, int(body["lookback_days"])))
    db.update_plugin(pid, **fields)
    return _plugin_view(pid)


@app.post("/admin/plugins/{pid}/run", dependencies=[admin])
async def run_now(pid: str, request: Request):
    body = await request.json() if (await request.body()) else {}
    status, msg, n = runner.run_plugin(pid, days=body.get("days"))
    return {"status": status, "message": msg, "records": n, "plugin": _plugin_view(pid)}


@app.post("/admin/plugins/{pid}/disconnect", dependencies=[admin])
def disconnect(pid: str):
    runner.context(pid).clear_state()
    return _plugin_view(pid)


@app.post("/admin/plugins/{pid}/test-ingest", dependencies=[admin])
async def test_ingest(pid: str, request: Request):
    try:
        n = runner.ingest(pid, await request.json())
        return {"status": "ok", "records": n}
    except PluginError as e:
        return {"status": "erreur", "message": str(e)}


@app.post("/admin/priority", dependencies=[admin])
async def set_priority(request: Request):
    order = (await request.json()).get("priority", [])
    db.set_setting("priority", [p for p in order if p in PLUGINS])
    return {"priority": runner.priority()}


@app.get("/admin/runs", dependencies=[admin])
def runs(limit: int = 100):
    return db.q("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,))


@app.get("/admin/data", dependencies=[admin])
def data(days: int = 14):
    end = date.today()
    start = end - timedelta(days=days - 1)
    return runner.merged_days(start.isoformat(), end.isoformat())


@app.get("/admin/keys", dependencies=[admin])
def keys():
    return security.list_keys()


@app.post("/admin/keys", dependencies=[admin])
async def add_key(request: Request):
    name = (await request.json()).get("name", "")
    return {"key": security.new_key(name)}


@app.delete("/admin/keys/{kid}", dependencies=[admin])
def del_key(kid: int):
    security.delete_key(kid)
    return {"ok": True}


@app.post("/admin/reload", dependencies=[admin])
def reload_plugins():
    load_all()
    for pid, p in PLUGINS.items():
        db.plugin_row(pid, p.default_interval_minutes)
    return overview()


# =====================================================================
#  Connexions OAuth (Withings…)
# =====================================================================

@app.get("/oauth/{pid}/start", include_in_schema=False)
def oauth_start(pid: str, request: Request):
    security.local_only(request)
    p = PLUGINS.get(pid)
    if not p or not p.uses_oauth:
        raise HTTPException(404)
    try:
        return RedirectResponse(p.oauth_start(runner.context(pid)))
    except PluginError as e:
        return HTMLResponse(_page("Connexion impossible", str(e), ok=False))


@app.get("/oauth/{pid}/callback", include_in_schema=False)
def oauth_callback(pid: str, request: Request):
    p = PLUGINS.get(pid)
    if not p or not p.uses_oauth:
        raise HTTPException(404)
    try:
        p.oauth_callback(runner.context(pid), dict(request.query_params))
        db.update_plugin(pid, enabled=1)
        threading.Thread(target=runner.run_plugin, args=(pid, 30, "première connexion"), daemon=True).start()
        return HTMLResponse(_page("Connecté ✔", f"{p.name} est relié à OmniAPI. Les 30 derniers jours sont en cours de récupération. "
                                               "Tu peux fermer cet onglet et revenir au tableau de bord."))
    except PluginError as e:
        return HTMLResponse(_page("Connexion impossible", str(e), ok=False))


def _page(title, text, ok=True):
    color = "#1E8449" if ok else "#C0392B"
    return (f"<html><body style='font-family:system-ui;padding:40px;text-align:center'>"
            f"<h2 style='color:{color}'>{title}</h2><p>{text}</p>"
            f"<p><a href='/'>Retour au tableau de bord</a></p></body></html>")


# =====================================================================
#  API publique (les services viennent lire ici, avec une clé)
# =====================================================================

api = Depends(security.require_key)


def _range(start, end, default_days=30):
    end = end or date.today().isoformat()
    if not start:
        start = (date.fromisoformat(end) - timedelta(days=default_days - 1)).isoformat()
    try:
        date.fromisoformat(start), date.fromisoformat(end)
    except ValueError:
        raise HTTPException(400, "Dates au format AAAA-MM-JJ")
    return start, end


def _split(v):
    return [s for s in (v or "").split(",") if s] or None


@app.get("/api/v1/metrics", dependencies=[api], tags=["Lecture"])
def api_metrics():
    """Liste des mesures disponibles."""
    return {k: {"label": v[0], "unit": v[1]} for k, v in METRICS.items()}


@app.get("/api/v1/days", dependencies=[api], tags=["Lecture"])
def api_days(start: str = None, end: str = None, metrics: str = None, sources: str = None):
    """Une ligne par jour, toutes sources fusionnées. Ex. /api/v1/days?start=2026-12-01&end=2026-12-07&metrics=weight_kg,calories_kcal"""
    s, e = _range(start, end)
    rows = runner.merged_days(s, e, _split(metrics), _split(sources))
    return {"start": s, "end": e, "days": rows}


@app.get("/api/v1/days/{day}", dependencies=[api], tags=["Lecture"])
def api_day(day: str):
    s, e = _range(day, day)
    return runner.merged_days(s, e)[0]


@app.get("/api/v1/latest", dependencies=[api], tags=["Lecture"])
def api_latest():
    """Dernière valeur connue de chaque mesure."""
    out = {}
    for m in METRICS:
        rows = db.q("SELECT plugin, day, value FROM records WHERE metric=? ORDER BY day DESC LIMIT 1", (m,))
        if rows:
            out[m] = rows[0]
    return out


@app.get("/api/v1/records", dependencies=[api], tags=["Lecture"])
def api_records(plugin: str = None, metric: str = None, start: str = None, end: str = None):
    """Valeurs brutes par source, sans fusion."""
    s, e = _range(start, end)
    sql = "SELECT plugin, metric, day, value, measured_at, updated_at FROM records WHERE day BETWEEN ? AND ?"
    params = [s, e]
    if plugin:
        sql += " AND plugin=?"
        params.append(plugin)
    if metric:
        sql += " AND metric=?"
        params.append(metric)
    return db.q(sql + " ORDER BY day, plugin, metric", params)


@app.get("/api/v1/export.csv", dependencies=[api], tags=["Lecture"], response_class=PlainTextResponse)
def api_csv(start: str = None, end: str = None, metrics: str = None, sep: str = ","):
    """Export CSV (compatible IMPORTDATA de Google Sheets). Mettre sep=; pour Excel en français."""
    s, e = _range(start, end)
    cols = _split(metrics) or list(METRICS)
    rows = runner.merged_days(s, e, cols)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";" if sep == ";" else ",")
    w.writerow(["date"] + cols)
    for r in rows:
        w.writerow([r["date"]] + [r.get(c, "") for c in cols])
    return PlainTextResponse(buf.getvalue(), media_type="text/csv; charset=utf-8")


@app.post("/api/v1/ingest/{pid}", dependencies=[api], tags=["Envoi"])
async def api_ingest(pid: str, request: Request):
    """Point d'entrée pour les sources qui envoient leurs données (application Health Connect du téléphone)."""
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(400, "Le corps doit être du JSON")
    try:
        n = runner.ingest(pid, payload)
    except PluginError as e:
        return JSONResponse({"status": "erreur", "message": str(e)}, status_code=422)
    return {"status": "ok", "records": n}


@app.get("/api/v1/health", tags=["Lecture"])
def health():
    """Vérifie que le serveur répond (sans clé)."""
    return {"status": "ok", "version": __version__}
