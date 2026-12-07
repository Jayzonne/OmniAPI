"""Modèle pour créer un nouveau plugin.

1. Copie ce dossier et renomme-le (sans « _ » au début), par exemple plugins/mon_service/
2. Change id, name et la logique de fetch()
3. Dans le tableau de bord, clique sur « Recharger les plugins » : il apparaît.

Règle : n'utilise que l'API officielle du service (pas de lecture de site web).

Les mesures disponibles sont dans omniapi/core/plugin_base.py (METRICS)."""

from datetime import timedelta

import requests

from omniapi.core.plugin_base import BasePlugin, Field, PluginError, Record


class Plugin(BasePlugin):
    id = "mon_service"
    name = "Mon service"
    icon = "🧩"
    description = "Explique ici ce que ce plugin récupère."
    mode = "pull"                     # "pull" = OmniAPI va chercher, "push" = le service envoie (voir health_connect)
    default_interval_minutes = 60
    metrics = ["steps"]
    fields = [
        Field("token", "Jeton d'accès", secret=True, help="Où le trouver…"),
    ]
    setup_steps = ["Étape 1…", "Étape 2…"]

    def fetch(self, ctx, start, end):
        token = ctx.config.get("token")
        if not token:
            raise PluginError("Renseigne le jeton dans la configuration.")
        records = []
        d = start
        while d <= end:
            # r = requests.get("https://exemple.com/api/steps", params={"date": d.isoformat()},
            #                  headers={"Authorization": f"Bearer {token}"}, timeout=30)
            # records.append(Record("steps", d.isoformat(), r.json()["steps"]))
            d += timedelta(days=1)
        return records
