# Santé Connect → Google Sheet

Petite appli Android qui lit **Santé Connect** avec la bibliothèque officielle de Google
(`androidx.health.connect:connect-client`) et envoie un total par jour à un script Google Apps Script,
qui l'écrit dans l'onglet **Suivi V2**.

Ce qu'elle envoie (lecture seule, rien n'est modifié dans Santé Connect) :

| Donnée | Calcul | Colonne de Suivi V2 |
|---|---|---|
| Poids | première pesée de la journée | B (écrit seulement si la case est vide) |
| Calories, protéines, glucides, lipides, fibres | total du jour calculé par Santé Connect | C, D, E, F, G |
| Pas | total du jour calculé par Santé Connect (sans doublons entre applis) | L |
| Sommeil | nuit rattachée au jour du réveil, temps d'éveil retiré | M |
| Eau | total du jour, en litres | Q |

## Installation

1. **Script Google** : dans le Sheet, *Extensions → Apps Script*, colle `SanteConnect_vers_Sheets.gs`,
   change `TOKEN`, puis *Déployer → Nouveau déploiement → Application Web*
   (Exécuter en tant que : moi ; Accès : tout le monde). Copie l'adresse qui finit par `/exec`.
2. **Appli** : sur le téléphone, télécharge
   [SanteConnectVersSheet.apk](https://github.com/Jayzonne/OmniAPI/releases/download/sante-connect/SanteConnectVersSheet.apk)
   et installe-le (autorise « sources inconnues » pour ton navigateur si Android le demande).
3. Dans l'appli : colle l'adresse et le mot de passe, appuie sur **Autoriser l'accès**, coche tout,
   puis **Envoyer maintenant**. Active **Envoi automatique toutes les heures**.

## Compiler

L'APK est compilé par GitHub Actions (`.github/workflows/sante-connect-apk.yml`) à chaque modification
de ce dossier, puis publié dans la release `sante-connect`. En local : `gradle assembleDebug` avec le SDK Android.
