/**
 * Health Connect -> Google Sheets (direct, sans PC)
 *
 * Ton appli « Santé Connect → Sheet » lit Santé Connect avec l'API officielle de Google
 * et envoie à ce script un total par jour (poids du matin, calories, macros, pas, sommeil, eau).
 * Le script les range dans l'onglet Suivi V2, sur la ligne du bon jour.
 * (L'onglet Suivi se remplit tout seul à partir de Suivi V2.)
 *
 * Installation : voir les étapes dans la conversation.
 */

const CONFIG = {
  // Mot de passe à recopier dans l'appli (champ « Mot de passe »).
  // Change-le pour un mot à toi.
  TOKEN: 'change-moi-123',

  // Onglets à remplir et numéro de colonne de chaque donnée (A = 1, B = 2…).
  // Supprime une ligne pour ne pas remplir une donnée.
  FEUILLES: {
    'Suivi V2': { date: 1, poids: 2, calories: 3, proteines: 4, glucides: 5, lipides: 6, fibres: 7, pas: 12, sommeil: 13, eau: 17 }
  },

  // Les calories, macros, pas et sommeil sont mis à jour au fil de la journée (repas ajoutés…).
  // Le poids, lui, n'est écrit que si la case est vide (ta saisie à la main est gardée).
  // Les formules ne sont jamais touchées.
  NE_PAS_ECRASER: ['poids'],

  ONGLET_BRUT: '_HealthConnect' // onglet technique (caché) qui évite de compter deux fois la même donnée
};

/* ---------- Réception des données envoyées par le téléphone ---------- */

function doPost(e) {
  try {
    if (!e || !e.parameter || e.parameter.token !== CONFIG.TOKEN) {
      return repondre_({ status: 'erreur', message: 'token invalide' });
    }
    const data = JSON.parse(e.postData.contents);
    const lock = LockService.getScriptLock();
    lock.waitLock(30000);
    try {
      if (Array.isArray(data.jours)) {
        // Format de l'appli : un total par jour, déjà calculé par Santé Connect
        const tot = {};
        data.jours.forEach(j => { if (j && /^\d{4}-\d{2}-\d{2}$/.test(j.date)) tot[j.date] = j; });
        ecrireTotaux_(tot);
        return repondre_({ status: 'ok', jours: Object.keys(tot).sort() });
      }
      // Ancien format (applis de type « webhook ») : relevés bruts
      const jours = enregistrer_(data);
      ecrireJours_(jours);
      return repondre_({ status: 'ok', jours: jours });
    } finally {
      lock.releaseLock();
    }
  } catch (err) {
    return repondre_({ status: 'erreur', message: String(err) });
  }
}

function doGet() {
  return repondre_({ status: 'ok', message: 'Le script Health Connect est en ligne.' });
}

function repondre_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

/* ---------- Stockage brut sans doublons ---------- */

function ongletBrut_() {
  const ss = SpreadsheetApp.getActive();
  let sh = ss.getSheetByName(CONFIG.ONGLET_BRUT);
  if (!sh) {
    sh = ss.insertSheet(CONFIG.ONGLET_BRUT);
    sh.appendRow(['type', 'clé', 'jour', 'heure', 'poids', 'calories', 'proteines', 'glucides', 'lipides', 'fibres', 'pas', 'sommeil_s']);
    sh.hideSheet();
  }
  return sh;
}

function jourLocal_(iso) {
  if (!iso) return null;
  const tz = SpreadsheetApp.getActive().getSpreadsheetTimeZone();
  return Utilities.formatDate(new Date(iso), tz, 'yyyy-MM-dd');
}

// Cherche une valeur numérique dont le nom contient un des mots donnés.
function num_(obj, mots, exclus) {
  exclus = exclus || [];
  for (const k in obj) {
    const kl = k.toLowerCase();
    if (typeof obj[k] === 'number' && mots.some(m => kl.indexOf(m) >= 0) && !exclus.some(x => kl.indexOf(x) >= 0)) {
      return obj[k];
    }
  }
  return '';
}

function enregistrer_(data) {
  const sh = ongletBrut_();
  const existants = {};
  const last = sh.getLastRow();
  if (last > 1) {
    sh.getRange(2, 1, last - 1, 2).getValues().forEach((r, i) => { existants[r[0] + '|' + r[1]] = i + 2; });
  }
  const lignes = [];
  const jours = {};
  function garder(type, cle, iso, valeurs) {
    const jour = jourLocal_(iso);
    if (!jour) return;
    jours[jour] = true;
    const ligne = [type, cle, jour, iso].concat(valeurs);
    const pos = existants[type + '|' + cle];
    if (pos) sh.getRange(pos, 1, 1, ligne.length).setValues([ligne]);
    else lignes.push(ligne);
  }

  (data.weight || []).forEach(w => {
    garder('poids', String(w.time), w.time, [num_(w, ['kilogram', 'weight']), '', '', '', '', '', '', '']);
  });
  (data.nutrition || []).forEach(n => {
    const cle = [n.start_time, n.end_time, n.name, n.meal_type, n.calories].join('|');
    garder('nutrition', cle, n.start_time, ['',
      num_(n, ['calorie', 'energy'], ['fat_calorie']),
      num_(n, ['protein']),
      num_(n, ['carb']),
      num_(n, ['total_fat', 'fat_grams', 'fat'], ['saturated', 'unsaturated', 'trans', 'monounsat', 'polyunsat', 'calorie']),
      num_(n, ['fiber', 'fibre']), '', '']);
  });
  (data.steps || []).forEach(s => {
    garder('pas', s.start_time + '|' + s.end_time, s.start_time, ['', '', '', '', '', '', num_(s, ['count', 'steps']), '']);
  });
  (data.sleep || []).forEach(s => {
    const fin = s.session_end_time || s.end_time;
    garder('sommeil', String(fin), fin, ['', '', '', '', '', '', '', num_(s, ['duration_seconds'])]);
  });

  if (lignes.length) sh.getRange(sh.getLastRow() + 1, 1, lignes.length, lignes[0].length).setValues(lignes);
  return Object.keys(jours).sort();
}

/* ---------- Totaux du jour et écriture dans les onglets ---------- */

function totaux_(jours) {
  const sh = ongletBrut_();
  const out = {};
  jours.forEach(j => out[j] = {});
  const last = sh.getLastRow();
  if (last < 2) return out;
  const premierPoids = {};
  sh.getRange(2, 1, last - 1, 12).getValues().forEach(r => {
    const [type, , jour, heure, poids, cal, p, g, l, f, pas, som] = r;
    const j = typeof jour === 'string' ? jour : Utilities.formatDate(jour, SpreadsheetApp.getActive().getSpreadsheetTimeZone(), 'yyyy-MM-dd');
    if (!out[j]) return;
    const t = out[j];
    const add = (k, v) => { if (v !== '' && v !== null) t[k] = (t[k] || 0) + Number(v); };
    if (type === 'poids' && poids !== '') {
      if (!premierPoids[j] || String(heure) < premierPoids[j]) { premierPoids[j] = String(heure); t.poids = Number(poids); }
    }
    if (type === 'nutrition') { add('calories', cal); add('proteines', p); add('glucides', g); add('lipides', l); add('fibres', f); }
    if (type === 'pas') add('pas', pas);
    if (type === 'sommeil') add('sommeil', som === '' ? '' : Number(som) / 3600);
  });
  return out;
}

function ecrireJours_(jours) {
  if (!jours.length) return;
  ecrireTotaux_(totaux_(jours));
}

function ecrireTotaux_(tot) {
  if (!Object.keys(tot).length) return;
  const ss = SpreadsheetApp.getActive();
  const tz = ss.getSpreadsheetTimeZone();
  Object.keys(CONFIG.FEUILLES).forEach(nom => {
    const sh = ss.getSheetByName(nom);
    if (!sh || sh.getLastRow() < 2) return;
    const cols = CONFIG.FEUILLES[nom];
    const n = sh.getLastRow();
    const dates = sh.getRange(1, cols.date, n, 1).getValues();
    dates.forEach((r, i) => {
      if (!(r[0] instanceof Date)) return;
      // dans Suivi V2, la ligne titre d'une semaine porte aussi une date : on l'ignore
      if (dates[i + 1] && dates[i + 1][0] === 'Objectifs') return;
      const ligne = i + 1;
      const jour = Utilities.formatDate(r[0], tz, 'yyyy-MM-dd');
      const t = tot[jour];
      if (!t) return;
      Object.keys(cols).forEach(k => {
        if (k === 'date' || t[k] === undefined || t[k] === null || t[k] === '') return;
        const cell = sh.getRange(ligne, cols[k]);
        if (cell.getFormula()) return;
        if (CONFIG.NE_PAS_ECRASER.indexOf(k) >= 0 && cell.getValue() !== '') return;
        const v = k === 'poids' || k === 'sommeil' || k === 'eau' ? Math.round(Number(t[k]) * 100) / 100 : Math.round(Number(t[k]));
        cell.setValue(v);
      });
    });
  });
}

/* ---------- Test sans téléphone : lance cette fonction depuis l'éditeur ---------- */

// Écrit des valeurs fictives au dimanche 28/03/2027 (dernier bloc de Suivi V2) pour vérifier que tout marche.
// Ensuite, efface simplement ces valeurs dans Suivi V2.
function testerAvecDesDonneesFictives() {
  const faux = {
    postData: { contents: JSON.stringify({
      source: 'test',
      jours: [{ date: '2027-03-28', poids: 104.3, calories: 2350, proteines: 160, glucides: 250, lipides: 70, fibres: 30, pas: 8234, sommeil: 7.25, eau: 2.5 }]
    }) },
    parameter: { token: CONFIG.TOKEN }
  };
  Logger.log(doPost(faux).getContent());
}
