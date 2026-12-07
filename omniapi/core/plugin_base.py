"""Ce que chaque plugin doit fournir. Un plugin = un dossier dans plugins/ avec un fichier plugin.py
qui définit une classe `Plugin` héritant de `BasePlugin`."""

import logging
from dataclasses import dataclass
from datetime import date
from typing import Optional

from . import db

# Catalogue commun des mesures : tous les plugins écrivent avec ces noms,
# ce qui permet de fusionner les sources et d'exposer une API unique.
METRICS = {
    "weight_kg": ("Poids", "kg"),
    "fat_ratio_pct": ("Masse grasse", "%"),
    "fat_mass_kg": ("Masse grasse", "kg"),
    "fat_free_mass_kg": ("Masse maigre", "kg"),
    "muscle_mass_kg": ("Masse musculaire", "kg"),
    "hydration_kg": ("Eau corporelle", "kg"),
    "bone_mass_kg": ("Masse osseuse", "kg"),
    "calories_kcal": ("Calories", "kcal"),
    "protein_g": ("Protéines", "g"),
    "carbs_g": ("Glucides", "g"),
    "fat_g": ("Lipides", "g"),
    "fiber_g": ("Fibres", "g"),
    "sugar_g": ("Sucres", "g"),
    "sodium_mg": ("Sodium", "mg"),
    "water_l": ("Eau bue", "L"),
    "steps": ("Pas", "pas"),
    "sleep_h": ("Sommeil", "h"),
    "active_kcal": ("Calories actives", "kcal"),
    "resting_hr_bpm": ("FC repos", "bpm"),
}


@dataclass
class Field:
    key: str
    label: str
    secret: bool = False
    help: str = ""
    placeholder: str = ""
    kind: str = "text"  # text | textarea | number


@dataclass
class Record:
    metric: str
    day: str            # AAAA-MM-JJ
    value: float
    measured_at: Optional[str] = None

    def as_dict(self):
        return {"metric": self.metric, "day": self.day, "value": self.value, "measured_at": self.measured_at}


class PluginError(Exception):
    """Erreur affichée telle quelle dans le tableau de bord."""


class Context:
    """Ce que le cœur met à disposition d'un plugin."""

    def __init__(self, plugin_id, base_url):
        self.plugin_id = plugin_id
        self.base_url = base_url
        self.log = logging.getLogger(f"plugin.{plugin_id}")

    # configuration saisie dans le tableau de bord
    @property
    def config(self):
        return db.plugin_row(self.plugin_id)["config"]

    # état interne du plugin (jetons OAuth, curseurs…)
    @property
    def state(self):
        return db.plugin_row(self.plugin_id)["state"]

    def save_state(self, **values):
        st = self.state
        st.update(values)
        db.update_plugin(self.plugin_id, state=st)

    def clear_state(self):
        db.update_plugin(self.plugin_id, state={})

    def oauth_redirect_uri(self):
        return f"{self.base_url}/oauth/{self.plugin_id}/callback"

    # stockage brut dédoublonné (utile pour les plugins qui reçoivent des données poussées)
    def store_items(self, kind, items):
        db.upsert_items(self.plugin_id, kind, items)

    def items(self, kind, days):
        return db.items_for(self.plugin_id, kind, days)


class BasePlugin:
    id = "base"
    name = "Plugin"
    description = ""
    icon = "🔌"
    mode = "pull"                 # "pull" : OmniAPI va chercher | "push" : la source envoie à OmniAPI
    fields: list = []
    metrics: list = []            # mesures fournies (clés de METRICS)
    default_interval_minutes = 60
    uses_oauth = False
    help_url = ""
    setup_steps: list = []        # étapes affichées dans le tableau de bord

    # --- à implémenter selon le mode ---
    def fetch(self, ctx: Context, start: date, end: date) -> list:
        """Mode pull : renvoie une liste de Record entre start et end (inclus)."""
        raise NotImplementedError

    def ingest(self, ctx: Context, payload: dict) -> list:
        """Mode push : reçoit un JSON envoyé par la source, renvoie des Record."""
        raise NotImplementedError

    # --- facultatif ---
    def status(self, ctx: Context) -> dict:
        """Renvoie {"connected": bool, "detail": str}."""
        missing = [f.label for f in self.fields if not ctx.config.get(f.key)]
        if missing:
            return {"connected": False, "detail": "À configurer : " + ", ".join(missing)}
        return {"connected": True, "detail": "Prêt"}

    def oauth_start(self, ctx: Context) -> str:
        raise NotImplementedError

    def oauth_callback(self, ctx: Context, params: dict) -> None:
        raise NotImplementedError

    def describe(self):
        return {
            "id": self.id, "name": self.name, "description": self.description, "icon": self.icon,
            "mode": self.mode, "uses_oauth": self.uses_oauth, "help_url": self.help_url,
            "setup_steps": self.setup_steps,
            "fields": [f.__dict__ for f in self.fields],
            "metrics": [{"key": m, "label": METRICS[m][0], "unit": METRICS[m][1]} for m in self.metrics if m in METRICS],
        }
