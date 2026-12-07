"""Plugin Health Connect (Android) : reçoit les données envoyées par le téléphone.

Samsung Health, MyFitnessPal, Google Fit, Withings… synchronisent tous leurs données dans Health Connect
sur le téléphone. L'application « Health Connect Webhook » (HC Webhook) lit Health Connect et envoie un JSON
à OmniAPI. Ce plugin transforme ce JSON en valeurs par jour.

Format attendu (celui de HC Webhook) :
{ "timestamp": "...", "timezone": "Europe/Paris",
  "weight": [{"kilograms": 104.6, "time": "..."}],
  "nutrition": [{"start_time": "...", "end_time": "...", "calories": 540, "protein_grams": 32,
                 "carbs_grams": 60, "fat_grams": 18, "dietary_fiber_grams": 6, "meal_type": "lunch"}],
  "steps": [{"count": 8421, "start_time": "...", "end_time": "..."}],
  "sleep": [{"session_end_time": "...", "duration_seconds": 27000}], ... }
"""

from collections import defaultdict
from datetime import datetime

from omniapi.core.plugin_base import BasePlugin, PluginError, Record

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None


def _local_day(ts, tz):
    """Convertit un horodatage ISO (souvent en UTC) en jour local AAAA-MM-JJ."""
    if not ts:
        return None
    dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    if dt.tzinfo is not None:
        if tz:
            dt = dt.astimezone(tz)
        else:
            dt = dt.astimezone()  # fuseau du PC
    return dt.date().isoformat()


def _num(d, *needles, exclude=()):
    """Cherche une valeur numérique dont la clé contient l'un des mots donnés."""
    for k, v in d.items():
        kl = k.lower()
        if any(n in kl for n in needles) and not any(e in kl for e in exclude) and isinstance(v, (int, float)):
            return float(v)
    return None


NUTRIENTS = {
    "calories_kcal": (("calorie", "energy"), ("fat_calorie",)),
    "protein_g": (("protein",), ()),
    "carbs_g": (("carb",), ()),
    "fat_g": (("total_fat", "fat_grams", "fat"), ("saturated", "unsaturated", "trans", "fat_calorie", "monounsat", "polyunsat")),
    "fiber_g": (("fiber", "fibre"), ()),
    "sugar_g": (("sugar",), ()),
}


class Plugin(BasePlugin):
    id = "health_connect"
    name = "Health Connect"
    icon = "📱"
    description = ("Reçoit ce que ton téléphone Android envoie : nutrition de MyFitnessPal, pas et sommeil de "
                   "Samsung Health, poids… tout ce qui passe par Health Connect.")
    mode = "push"
    fields = []
    metrics = ["weight_kg", "fat_ratio_pct", "calories_kcal", "protein_g", "carbs_g", "fat_g", "fiber_g",
               "sugar_g", "steps", "sleep_h", "water_l"]
    help_url = "https://github.com/mcnaveen/health-connect-webhook"
    setup_steps = [
        "Sur ton téléphone, dans MyFitnessPal et Samsung Health, active la synchronisation avec Health Connect.",
        "Installe l'application « Health Connect Webhook » (HC Webhook) depuis le Play Store et autorise la lecture "
        "de : Nutrition, Poids, Pas, Sommeil, Hydratation.",
        "Dans HC Webhook, ajoute l'adresse d'envoi affichée ci-dessous (elle contient ta clé d'API).",
        "Ton téléphone doit être sur le même Wi-Fi que le PC, et le PC allumé avec OmniAPI ouvert.",
        "Lance une synchronisation manuelle dans HC Webhook : la ligne « Dernière réception » doit se mettre à jour ici.",
    ]

    def status(self, ctx):
        last = ctx.state.get("last_received")
        if not last:
            return {"connected": False, "detail": "En attente des premières données du téléphone"}
        return {"connected": True, "detail": f"Dernière réception : {last}"}

    def ingest(self, ctx, payload):
        if not isinstance(payload, dict):
            raise PluginError("Format inattendu : un objet JSON était attendu.")
        tz = None
        if ZoneInfo and payload.get("timezone"):
            try:
                tz = ZoneInfo(payload["timezone"])
            except Exception:
                tz = None

        touched = set()

        def keep(kind, rows, key_fn, day_fn):
            items = []
            for r in rows or []:
                if not isinstance(r, dict):
                    continue
                day = day_fn(r)
                if not day:
                    continue
                items.append((key_fn(r), day, r))
                touched.add(day)
            if items:
                ctx.store_items(kind, items)

        keep("weight", payload.get("weight"), lambda r: str(r.get("time")), lambda r: _local_day(r.get("time"), tz))
        keep("body_fat", payload.get("body_fat"), lambda r: str(r.get("time")), lambda r: _local_day(r.get("time"), tz))
        keep("nutrition", payload.get("nutrition"),
             lambda r: "|".join(str(r.get(k)) for k in ("start_time", "end_time", "name", "meal_type", "calories")),
             lambda r: _local_day(r.get("start_time"), tz))
        keep("steps", payload.get("steps"), lambda r: f"{r.get('start_time')}|{r.get('end_time')}",
             lambda r: _local_day(r.get("start_time"), tz))
        keep("sleep", payload.get("sleep"), lambda r: str(r.get("session_end_time") or r.get("end_time")),
             lambda r: _local_day(r.get("session_end_time") or r.get("end_time"), tz))
        keep("hydration", payload.get("hydration"), lambda r: f"{r.get('start_time')}|{r.get('end_time')}",
             lambda r: _local_day(r.get("start_time"), tz))

        ctx.save_state(last_received=datetime.now().strftime("%d/%m %H:%M"),
                       last_keys=sorted(k for k, v in payload.items() if isinstance(v, list)))
        return self._aggregate(ctx, sorted(touched))

    def _aggregate(self, ctx, days):
        """Recalcule les totaux de chaque jour à partir de toutes les données reçues (sans doublons)."""
        out = []
        # poids : première pesée du jour
        first = {}
        for day, r in ctx.items("weight", days):
            kg = _num(r, "kilogram", "weight")
            if kg is not None and (day not in first or str(r.get("time")) < first[day][0]):
                first[day] = (str(r.get("time")), kg)
        out += [Record("weight_kg", d, round(v, 2), t) for d, (t, v) in first.items()]

        fat = {}
        for day, r in ctx.items("body_fat", days):
            pct = _num(r, "percent")
            if pct is not None:
                fat[day] = pct
        out += [Record("fat_ratio_pct", d, round(v, 1)) for d, v in fat.items()]

        # nutrition : somme des repas du jour
        totals = defaultdict(lambda: defaultdict(float))
        for day, r in ctx.items("nutrition", days):
            for metric, (needles, excl) in NUTRIENTS.items():
                v = _num(r, *needles, exclude=excl)
                if v is not None:
                    if metric == "calories_kcal" and v > 20000:  # certaines sources envoient des calories, pas des kcal
                        v = v / 1000
                    totals[day][metric] += v
        for day, vals in totals.items():
            out += [Record(m, day, round(v, 1)) for m, v in vals.items()]

        steps = defaultdict(float)
        for day, r in ctx.items("steps", days):
            steps[day] += _num(r, "count", "steps") or 0
        out += [Record("steps", d, v) for d, v in steps.items() if v]

        sleep = defaultdict(float)
        for day, r in ctx.items("sleep", days):
            sleep[day] += (_num(r, "duration_seconds") or 0) / 3600
        out += [Record("sleep_h", d, round(v, 2)) for d, v in sleep.items() if v]

        water = defaultdict(float)
        for day, r in ctx.items("hydration", days):
            water[day] += _num(r, "liter", "litre") or 0
        out += [Record("water_l", d, round(v, 2)) for d, v in water.items() if v]
        return out
