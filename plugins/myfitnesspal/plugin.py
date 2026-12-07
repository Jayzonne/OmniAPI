"""Plugin MyFitnessPal (non officiel) : lit les totaux du journal alimentaire avec ta session de connexion.

MyFitnessPal n'a pas d'API publique. Ce plugin lit la page « Journal alimentaire » comme ton navigateur,
avec le cookie de session que tu colles dans le tableau de bord. Il ne contourne aucune protection :
si MyFitnessPal bloque la requête, le plugin le signale et il vaut mieux passer par le plugin Health Connect
(MyFitnessPal y synchronise déjà tes calories et tes macros)."""

import re
from datetime import timedelta

import requests
from bs4 import BeautifulSoup

from omniapi.core.plugin_base import BasePlugin, Field, PluginError, Record

BASE = "https://www.myfitnesspal.com"
COOKIE_NAME = "__Secure-next-auth.session-token"

# nom de colonne MyFitnessPal (FR ou EN) -> mesure OmniAPI
COLUMNS = {
    "calories": "calories_kcal", "kcal": "calories_kcal",
    "protein": "protein_g", "protéines": "protein_g", "proteines": "protein_g",
    "carbs": "carbs_g", "glucides": "carbs_g",
    "fat": "fat_g", "lipides": "fat_g", "graisses": "fat_g",
    "fiber": "fiber_g", "fibres": "fiber_g", "fibre": "fiber_g",
    "sugar": "sugar_g", "sucres": "sugar_g", "sucre": "sugar_g",
    "sodium": "sodium_mg",
}


def parse_diary(html):
    """Extrait la ligne « Totaux » du journal. Renvoie {mesure: valeur}."""
    soup = BeautifulSoup(html, "html.parser")
    header = soup.select_one("tr.meal_header")
    total = soup.select_one("tr.total")
    if not header or not total:
        return None
    names = [td.get_text(" ", strip=True).split()[0].lower() if td.get_text(strip=True) else ""
             for td in header.find_all("td")]
    values = [td.get_text(" ", strip=True) for td in total.find_all("td")]
    out = {}
    for name, raw in zip(names[1:], values[1:]):
        metric = COLUMNS.get(name)
        if not metric:
            continue
        # « 2 335 », « 2,335 » ou « 2 335 » (espace insécable) -> 2335
        num = re.sub(r"[\s  ,]", "", raw or "")
        num = re.match(r"-?\d+(\.\d+)?", num)
        num = num.group(0) if num else ""
        if num in ("", "-"):
            continue
        out[metric] = float(num)
    return out


class Plugin(BasePlugin):
    id = "myfitnesspal"
    name = "MyFitnessPal"
    icon = "🥗"
    description = "Calories et macros du jour, lues dans ton journal MyFitnessPal (non officiel)."
    mode = "pull"
    default_interval_minutes = 120
    metrics = ["calories_kcal", "protein_g", "carbs_g", "fat_g", "fiber_g", "sugar_g", "sodium_mg"]
    fields = [
        Field("cookie", "Cookie de session", secret=True, kind="textarea",
              help=f"La valeur du cookie {COOKIE_NAME} (ou tout l'en-tête Cookie). Voir les étapes ci-dessous.",
              placeholder="eyJhbGciOi…"),
        Field("username", "Nom d'utilisateur MyFitnessPal",
              help="Celui de ton profil (pas l'e-mail). Laisse vide pour le détecter automatiquement."),
    ]
    setup_steps = [
        "Dans Chrome ou Edge sur ton PC, connecte-toi sur myfitnesspal.com.",
        "Appuie sur F12, onglet « Application » (ou « Stockage »), puis Cookies → https://www.myfitnesspal.com.",
        f"Copie la valeur de « {COOKIE_NAME} » et colle-la ci-dessous, puis enregistre.",
        "Pour que ton journal affiche les fibres, ajoute la colonne « Fibres » dans les réglages de MyFitnessPal.",
        "La session dure environ 30 jours : si le plugin affiche « session expirée », recopie le cookie.",
    ]

    def _session(self, ctx):
        raw = (ctx.config.get("cookie") or "").strip()
        if not raw:
            raise PluginError("Colle ton cookie de session MyFitnessPal dans la configuration.")
        s = requests.Session()
        s.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
            "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
            "Cookie": raw if "=" in raw else f"{COOKIE_NAME}={raw}",
        })
        return s

    @staticmethod
    def _check(resp):
        text = resp.text[:3000].lower()
        if resp.status_code in (403, 429, 503) or "just a moment" in text or "cf-chl" in text:
            raise PluginError("MyFitnessPal a bloqué la lecture automatique (protection anti-robot). "
                              "Utilise plutôt le plugin Health Connect : MyFitnessPal y envoie déjà tes calories et macros.")
        if "/account/login" in resp.url or resp.status_code == 401:
            raise PluginError("Session MyFitnessPal expirée : recopie ton cookie depuis le navigateur.")
        if resp.status_code >= 400:
            raise PluginError(f"MyFitnessPal a répondu {resp.status_code}.")

    def _username(self, ctx, s):
        if ctx.config.get("username"):
            return ctx.config["username"].strip()
        if ctx.state.get("username"):
            return ctx.state["username"]
        r = s.get(f"{BASE}/api/auth/session", timeout=30)
        self._check(r)
        try:
            user = r.json().get("user", {})
        except ValueError:
            user = {}
        name = user.get("username") or user.get("name")
        if not name:
            raise PluginError("Impossible de trouver ton nom d'utilisateur : renseigne-le dans la configuration.")
        ctx.save_state(username=name)
        return name

    def fetch(self, ctx, start, end):
        s = self._session(ctx)
        user = self._username(ctx, s)
        records, d = [], start
        while d <= end:
            r = s.get(f"{BASE}/food/diary/{user}", params={"date": d.isoformat()}, timeout=30)
            self._check(r)
            totals = parse_diary(r.text)
            if totals is None and d == start:
                raise PluginError("Journal introuvable dans la page reçue : vérifie le nom d'utilisateur.")
            if totals and not totals.get("calories_kcal"):
                totals = None  # journal vide ce jour-là : on n'écrit pas de zéros
            for metric, val in (totals or {}).items():
                records.append(Record(metric, d.isoformat(), val))
            d += timedelta(days=1)
        return records
