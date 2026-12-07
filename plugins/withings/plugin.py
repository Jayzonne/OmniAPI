"""Plugin Withings : poids et composition corporelle via l'API publique officielle (gratuite)."""

import secrets
import time
from datetime import datetime, timedelta
from urllib.parse import urlencode

import requests

from omniapi.core.plugin_base import BasePlugin, Field, PluginError, Record

AUTH_URL = "https://account.withings.com/oauth2_user/authorize2"
TOKEN_URL = "https://wbsapi.withings.net/v2/oauth2"
MEASURE_URL = "https://wbsapi.withings.net/measure"

# type Withings -> mesure OmniAPI
TYPES = {
    1: "weight_kg",
    5: "fat_free_mass_kg",
    6: "fat_ratio_pct",
    8: "fat_mass_kg",
    76: "muscle_mass_kg",
    77: "hydration_kg",
    88: "bone_mass_kg",
}


class Plugin(BasePlugin):
    id = "withings"
    name = "Withings"
    icon = "⚖️"
    description = "Poids et composition corporelle de ta balance, via l'API officielle Withings."
    mode = "pull"
    uses_oauth = True
    default_interval_minutes = 60
    metrics = list(TYPES.values())
    help_url = "https://developer.withings.com/dashboard/"
    fields = [
        Field("client_id", "Client ID", help="Donné par Withings quand tu crées ton application développeur."),
        Field("client_secret", "Client Secret", secret=True),
        Field("callback_url", "Adresse de retour (facultatif)",
              help="Laisse vide. À remplir seulement si Withings refuse localhost (voir le guide, partie 4).",
              placeholder="http://localhost:8765/oauth/withings/callback"),
    ]
    setup_steps = [
        "Crée un compte gratuit sur developer.withings.com (bouton « Get started »), cloud public.",
        "Crée une application de type « Public API integration ».",
        "Dans « Callback URL », colle exactement : http://localhost:8765/oauth/withings/callback",
        "Copie le Client ID et le Client Secret ci-dessous, enregistre, puis clique sur « Connecter mon compte ».",
    ]

    # ---------- connexion ----------

    def status(self, ctx):
        cfg = ctx.config
        if not cfg.get("client_id") or not cfg.get("client_secret"):
            return {"connected": False, "detail": "Renseigne le Client ID et le Client Secret"}
        if not ctx.state.get("refresh_token"):
            return {"connected": False, "detail": "Clique sur « Connecter mon compte »"}
        return {"connected": True, "detail": "Compte Withings relié"}

    def oauth_start(self, ctx):
        cfg = ctx.config
        if not cfg.get("client_id"):
            raise PluginError("Renseigne d'abord le Client ID et le Client Secret, puis enregistre.")
        state = secrets.token_urlsafe(12)
        ctx.save_state(oauth_state=state)
        return AUTH_URL + "?" + urlencode({
            "response_type": "code",
            "client_id": cfg["client_id"],
            "scope": "user.metrics",
            "state": state,
            "redirect_uri": self._redirect(ctx),
        })

    def oauth_callback(self, ctx, params):
        if params.get("error"):
            raise PluginError(f"Withings a refusé l'accès : {params.get('error')}")
        if params.get("state") != ctx.state.get("oauth_state"):
            raise PluginError("Lien de connexion expiré. Recommence depuis le tableau de bord.")
        self._token(ctx, grant_type="authorization_code", code=params.get("code"),
                    redirect_uri=self._redirect(ctx))

    @staticmethod
    def _redirect(ctx):
        return (ctx.config.get("callback_url") or "").strip() or ctx.oauth_redirect_uri()

    def _token(self, ctx, **params):
        cfg = ctx.config
        data = {"action": "requesttoken", "client_id": cfg.get("client_id"),
                "client_secret": cfg.get("client_secret"), **params}
        r = requests.post(TOKEN_URL, data=data, timeout=30).json()
        if r.get("status") != 0:
            raise PluginError(f"Withings refuse la connexion (code {r.get('status')}) : {r.get('error', r)}. "
                              "Vérifie le Client ID, le Secret et l'URL de retour.")
        b = r["body"]
        ctx.save_state(access_token=b["access_token"], refresh_token=b["refresh_token"],
                       expires_at=time.time() + int(b.get("expires_in", 10800)) - 120, userid=b.get("userid"))
        return b["access_token"]

    def _access_token(self, ctx, force_refresh=False):
        st = ctx.state
        if not st.get("refresh_token"):
            raise PluginError("Compte Withings non relié : clique sur « Connecter mon compte ».")
        if not force_refresh and time.time() < st.get("expires_at", 0):
            return st["access_token"]
        return self._token(ctx, grant_type="refresh_token", refresh_token=st["refresh_token"])

    # ---------- récupération ----------

    def fetch(self, ctx, start, end):
        t0 = int(datetime.combine(start, datetime.min.time()).timestamp())
        t1 = int(datetime.combine(end + timedelta(days=1), datetime.min.time()).timestamp())
        groups, offset, token = [], None, self._access_token(ctx)
        for attempt in range(20):
            data = {"action": "getmeas", "meastypes": ",".join(map(str, TYPES)), "category": 1,
                    "startdate": t0, "enddate": t1}
            if offset:
                data["offset"] = offset
            r = requests.post(MEASURE_URL, data=data, headers={"Authorization": f"Bearer {token}"}, timeout=30).json()
            if r.get("status") == 401 and attempt == 0:
                token = self._access_token(ctx, force_refresh=True)
                continue
            if r.get("status") != 0:
                raise PluginError(f"Erreur Withings (code {r.get('status')}) : {r.get('error', '')}")
            body = r.get("body", {})
            groups += body.get("measuregrps", [])
            if not body.get("more"):
                break
            offset = body.get("offset")

        # une valeur par jour et par mesure : la première pesée de la journée (celle du matin)
        best = {}
        for g in groups:
            when = datetime.fromtimestamp(g["date"])
            day = when.date().isoformat()
            for m in g.get("measures", []):
                metric = TYPES.get(m.get("type"))
                if not metric:
                    continue
                val = m["value"] * (10 ** m["unit"])
                k = (metric, day)
                if k not in best or g["date"] < best[k][0]:
                    best[k] = (g["date"], val, when)
        return [Record(metric, day, round(v, 2), w.isoformat(timespec="minutes"))
                for (metric, day), (_, v, w) in best.items()]
