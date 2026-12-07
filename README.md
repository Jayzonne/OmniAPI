# OmniAPI

OmniAPI récupère tes données de santé et de nutrition (Withings, MyFitnessPal, Samsung Health…) et les rassemble dans **une seule API** que tes autres services peuvent venir lire.

- **Chaque source est un plugin** : un dossier dans `plugins/`.
- **Un tableau de bord** dans ton navigateur gère les connexions, les récupérations, les données et les clés d'accès.
- **Tout reste sur ton PC.** La base de données est dans `data/`, et rien n'est envoyé ailleurs.

---

## 1. Installation (une seule fois)

1. Dézippe le dossier `OmniAPI` où tu veux, par exemple dans `Documents`.
2. Double-clique sur **`Lancer OmniAPI.bat`**.
   - Si Python n'est pas installé, la page de téléchargement s'ouvre. Installe Python 3 en **cochant « Add python.exe to PATH »**, puis relance le fichier.
   - La première fois, l'installation prend environ une minute.
3. Le tableau de bord s'ouvre tout seul sur **http://localhost:8765**.
4. Si Windows te demande l'autorisation du pare-feu, accepte pour les **réseaux privés**. C'est ce qui permet à ton téléphone d'envoyer ses données.

**Pour qu'OmniAPI tourne en permanence**, double-clique sur **`Demarrer avec Windows.bat`**. Il se lancera alors en arrière-plan, sans fenêtre, à chaque démarrage du PC. Pour annuler, utilise `Ne plus demarrer avec Windows.bat`.

> OmniAPI ne récupère des données que quand le PC est allumé. S'il a été éteint, il rattrape automatiquement les jours manqués au redémarrage (3 derniers jours par défaut, réglable dans chaque plugin).

---

## 2. Brancher tes sources

Tout se fait dans l'onglet **Connexions**. Chaque carte a une section « Configuration et mode d'emploi » avec les étapes détaillées.

### ⚖️ Withings (poids, masse grasse, masse musculaire…)

Ce plugin passe par l'API officielle et gratuite de Withings.

1. Crée un compte gratuit sur **developer.withings.com**, en choisissant le cloud public.
2. Crée une application de type **Public API integration**.
3. Dans **Callback URL**, mets : `http://localhost:8765/oauth/withings/callback`
4. Copie le **Client ID** et le **Client Secret** dans la carte Withings, puis clique sur **Enregistrer**.
5. Clique sur **Connecter mon compte** et autorise l'accès. Les 30 derniers jours sont importés.

> Si Withings refuse l'adresse `localhost` à l'étape 3, utilise l'adresse publique décrite dans la partie 4 (« Accès depuis Internet ») et mets la même adresse suivie de `/oauth/withings/callback`.
>
> Les comptes Withings créés après le 12 octobre 2026 doivent avoir un abonnement Withings+ pour partager leurs données avec une application gratuite.

### 📱 Health Connect (Samsung Health, MyFitnessPal, Google Fit… sur Android)

C'est la voie **la plus fiable pour MyFitnessPal**, parce que l'appli envoie déjà tes calories et tes macros dans Health Connect.

1. Dans **MyFitnessPal** et **Samsung Health**, active la synchronisation avec **Health Connect**.
2. Installe **Health Connect Webhook (HC Webhook)** depuis le Play Store, puis autorise la lecture de : Nutrition, Poids, Pas, Sommeil, Hydratation.
3. Dans le tableau de bord, carte Health Connect, copie l'**adresse d'envoi**. Elle ressemble à `http://192.168.x.x:8765/api/v1/ingest/health_connect?key=…`
4. Colle-la dans HC Webhook comme URL de webhook, puis choisis une synchronisation régulière (par exemple toutes les heures).
5. Lance une synchronisation manuelle : la carte doit afficher « Dernière réception ».

> Le téléphone doit être sur le même Wi-Fi que le PC. Pour envoyer depuis la 4G, voir la partie 4.

### 🥗 MyFitnessPal (lecture directe, non officielle)

MyFitnessPal n'a pas d'API publique. Ce plugin lit ton journal alimentaire avec ta session de connexion, comme le ferait ton navigateur.

1. Connecte-toi sur **myfitnesspal.com** dans Chrome ou Edge.
2. Appuie sur **F12**, puis va dans l'onglet **Application** → **Cookies** → `https://www.myfitnesspal.com`.
3. Copie la valeur de **`__Secure-next-auth.session-token`** et colle-la dans la carte MyFitnessPal.
4. Pour récupérer les fibres, ajoute la colonne « Fibres » dans les réglages du journal MyFitnessPal.

> La session dure environ 30 jours. Si MyFitnessPal bloque la lecture automatique, le plugin l'indique clairement : passe alors par Health Connect. OmniAPI ne contourne pas les protections du site.

---

## 3. Utiliser l'API

L'onglet **Accès API** contient tes clés et des adresses prêtes à copier. La documentation interactive complète est sur **http://localhost:8765/docs**.

| Adresse | Ce que ça renvoie |
|---|---|
| `/api/v1/days?start=2026-12-01&end=2026-12-07` | Une ligne par jour, toutes sources fusionnées (JSON) |
| `/api/v1/days?metrics=weight_kg,calories_kcal` | Seulement certaines mesures |
| `/api/v1/days/2026-12-07` | Un seul jour |
| `/api/v1/latest` | Dernière valeur connue de chaque mesure |
| `/api/v1/records?plugin=withings` | Valeurs brutes d'une source, sans fusion |
| `/api/v1/export.csv?start=2026-11-01` | Export CSV (ajoute `&sep=;` pour Excel en français) |
| `/api/v1/metrics` | Liste des mesures |

**La clé** se passe dans l'adresse (`?key=omni_…`) ou dans l'en-tête `X-API-Key`. Supprimer une clé coupe l'accès du service qui l'utilise.

**Mesures disponibles** : `weight_kg`, `fat_ratio_pct`, `fat_mass_kg`, `fat_free_mass_kg`, `muscle_mass_kg`, `hydration_kg`, `bone_mass_kg`, `calories_kcal`, `protein_g`, `carbs_g`, `fat_g`, `fiber_g`, `sugar_g`, `sodium_mg`, `water_l`, `steps`, `sleep_h`, `active_kcal`, `resting_hr_bpm`.

**Priorité des sources** : si deux sources donnent la même mesure le même jour, c'est celle qui est en haut de la liste qui gagne (réglable dans Accès API). Par défaut, l'ordre est Withings, puis MyFitnessPal, puis Health Connect.

---

## 4. Accès depuis Internet (Google Sheets, téléphone en 4G…)

Par défaut, OmniAPI n'est joignable que depuis ton PC et ton Wi-Fi. Les services qui tournent sur Internet (Google Sheets, Zapier…) ne peuvent donc pas l'atteindre.

La solution gratuite la plus simple est un tunnel **Cloudflare** :

1. Télécharge `cloudflared` pour Windows sur le site de Cloudflare.
2. Dans un terminal, lance : `cloudflared tunnel --url http://localhost:8765`
3. Il affiche une adresse publique en `https://….trycloudflare.com`. Remplace `http://localhost:8765` par cette adresse dans tes URL d'API.

Exemple dans Google Sheets :
```
=IMPORTDATA("https://xxxx.trycloudflare.com/api/v1/export.csv?start=2026-11-01&key=omni_…")
```

> Seule l'API (protégée par clé) est accessible ainsi. Le tableau de bord, lui, reste réservé au PC. L'adresse `trycloudflare` change à chaque lancement : pour une adresse fixe, crée un tunnel nommé (compte Cloudflare gratuit).

---

## 5. Ajouter un plugin

1. Copie le dossier `plugins/_modele` et renomme-le, par exemple `plugins/garmin`.
2. Dans `plugin.py`, change `id`, `name`, `fields` (ce que l'utilisateur doit saisir) et la fonction `fetch()`, qui renvoie des `Record(mesure, "AAAA-MM-JJ", valeur)`.
3. Dans le tableau de bord, clique sur **Recharger les plugins**.

Un plugin peut :
- **aller chercher** les données (`mode = "pull"`, avec la fonction `fetch`) : c'est le cas de Withings et de MyFitnessPal ;
- **recevoir** des données envoyées par une source (`mode = "push"`, avec la fonction `ingest`) : c'est le cas de Health Connect.

Il peut aussi utiliser une connexion OAuth (`uses_oauth = True`, avec `oauth_start` et `oauth_callback`), comme le fait Withings.

---

## Organisation des fichiers

```
OmniAPI/
├─ Lancer OmniAPI.bat           ← double-clic pour démarrer
├─ Demarrer avec Windows.bat    ← lancement automatique en arrière-plan
├─ omniapi/                     ← le cœur (serveur, base, planificateur, tableau de bord)
│  ├─ core/  db.py · loader.py · runner.py · security.py · plugin_base.py
│  └─ dashboard/index.html
├─ plugins/                     ← un dossier = une source
│  ├─ withings/plugin.py
│  ├─ myfitnesspal/plugin.py
│  ├─ health_connect/plugin.py
│  └─ _modele/plugin.py         ← point de départ pour un nouveau plugin
└─ data/                        ← ta base de données et le journal (créés au lancement)
```

## En cas de problème

- **Le tableau de bord ne s'ouvre pas** : va sur http://localhost:8765. Si OmniAPI tourne en arrière-plan, le journal se trouve dans `data/omniapi.log`.
- **Une source est en erreur** : le message exact est sur sa carte et dans l'onglet **Journal**.
- **Le téléphone n'arrive pas à envoyer** : vérifie que le téléphone et le PC sont sur le même Wi-Fi, et que le pare-feu Windows autorise Python sur les réseaux privés.
