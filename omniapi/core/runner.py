"""Exécution des récupérations : à la demande (bouton du tableau de bord) ou automatiquement (planificateur)."""

import logging
import threading
from datetime import date, datetime, timedelta

from . import db
from .loader import PLUGINS
from .plugin_base import Context, PluginError, Record

log = logging.getLogger("runner")
_running = set()
_guard = threading.Lock()
BASE_URL = {"value": "http://localhost:8765"}


def context(pid):
    return Context(pid, BASE_URL["value"])


def save(pid, records):
    rows = [r.as_dict() if isinstance(r, Record) else r for r in records]
    return db.upsert_records(pid, rows)


def run_plugin(pid, days=None, trigger="manuel"):
    """Lance la récupération d'un plugin « pull ». Renvoie (statut, message, nombre)."""
    plugin = PLUGINS.get(pid)
    if not plugin:
        return "erreur", f"Plugin inconnu : {pid}", 0
    if plugin.mode != "pull":
        return "info", "Ce plugin reçoit les données envoyées par ton téléphone : rien à aller chercher.", 0
    with _guard:
        if pid in _running:
            return "info", "Une récupération est déjà en cours.", 0
        _running.add(pid)
    row = db.plugin_row(pid, plugin.default_interval_minutes)
    days = days or row["lookback_days"] or 3
    end = date.today()
    start = end - timedelta(days=days - 1)
    run_id = db.start_run(pid)
    try:
        records = plugin.fetch(context(pid), start, end) or []
        n = save(pid, records)
        status, msg = "ok", f"{n} valeur(s) récupérée(s) du {start:%d/%m} au {end:%d/%m} ({trigger})"
    except PluginError as e:
        status, msg, n = "erreur", str(e), 0
    except Exception as e:  # erreur imprévue : on la garde lisible
        log.exception("Erreur %s", pid)
        status, msg, n = "erreur", f"{type(e).__name__} : {e}", 0
    finally:
        with _guard:
            _running.discard(pid)
    db.end_run(run_id, status, msg, n)
    db.update_plugin(pid, last_run=db.now(), last_status=status, last_message=msg)
    return status, msg, n


def ingest(pid, payload):
    plugin = PLUGINS.get(pid)
    if not plugin or plugin.mode != "push":
        raise PluginError("Ce plugin n'accepte pas de données envoyées.")
    row = db.plugin_row(pid, plugin.default_interval_minutes)
    if not row["enabled"]:
        raise PluginError("Ce plugin est désactivé dans le tableau de bord.")
    run_id = db.start_run(pid)
    try:
        records = plugin.ingest(context(pid), payload) or []
        n = save(pid, records)
        status, msg = "ok", f"{n} valeur(s) reçue(s) du téléphone"
    except PluginError as e:
        status, msg, n = "erreur", str(e), 0
    except Exception as e:
        log.exception("Erreur ingestion %s", pid)
        status, msg, n = "erreur", f"{type(e).__name__} : {e}", 0
    db.end_run(run_id, status, msg, n)
    db.update_plugin(pid, last_run=db.now(), last_status=status, last_message=msg)
    if status != "ok":
        raise PluginError(msg)
    return n


def _due(row):
    if not row["enabled"] or not row["interval_minutes"]:
        return False
    if not row["last_run"]:
        return True
    last = datetime.fromisoformat(row["last_run"])
    return datetime.now() - last >= timedelta(minutes=row["interval_minutes"])


def scheduler_loop(stop_event):
    log.info("Planificateur démarré")
    while not stop_event.is_set():
        for pid, plugin in list(PLUGINS.items()):
            if plugin.mode != "pull":
                continue
            try:
                row = db.plugin_row(pid, plugin.default_interval_minutes)
                if _due(row) and plugin.status(context(pid)).get("connected"):
                    threading.Thread(target=run_plugin, args=(pid, None, "auto"), daemon=True).start()
            except Exception:
                log.exception("Planificateur : %s", pid)
        stop_event.wait(30)


# ---------- fusion des sources ----------

def priority():
    order = db.get_setting("priority") or ["withings", "myfitnesspal", "health_connect"]
    known = [p for p in order if p in PLUGINS]
    return known + [p for p in PLUGINS if p not in known]


def merged_days(start, end, metrics=None, plugins=None):
    """Une ligne par jour : pour chaque mesure, la valeur de la source la plus prioritaire."""
    rows = db.q("SELECT plugin, metric, day, value FROM records WHERE day BETWEEN ? AND ?", (start, end))
    order = {p: i for i, p in enumerate(priority())}
    best = {}
    for r in rows:
        if plugins and r["plugin"] not in plugins:
            continue
        if metrics and r["metric"] not in metrics:
            continue
        k = (r["day"], r["metric"])
        if k not in best or order.get(r["plugin"], 99) < order.get(best[k]["plugin"], 99):
            best[k] = r
    days = {}
    d = datetime.strptime(start, "%Y-%m-%d").date()
    stop = datetime.strptime(end, "%Y-%m-%d").date()
    while d <= stop:
        days[d.isoformat()] = {"date": d.isoformat()}
        d += timedelta(days=1)
    for (day, metric), r in best.items():
        days.setdefault(day, {"date": day})[metric] = round(r["value"], 2)
        days[day].setdefault("_sources", {})[metric] = r["plugin"]
    return [days[k] for k in sorted(days)]
