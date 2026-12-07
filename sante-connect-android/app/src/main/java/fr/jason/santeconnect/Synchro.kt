package fr.jason.santeconnect

import android.content.Context
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import androidx.work.workDataOf
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.concurrent.TimeUnit

/** Réglages enregistrés sur le téléphone. */
class Reglages(context: Context) {
    private val sp = context.getSharedPreferences("reglages", Context.MODE_PRIVATE)
    var adresse: String
        get() = sp.getString("adresse", "") ?: ""
        set(v) = sp.edit().putString("adresse", v.trim()).apply()
    var motDePasse: String
        get() = sp.getString("token", "") ?: ""
        set(v) = sp.edit().putString("token", v.trim()).apply()
    var auto: Boolean
        get() = sp.getBoolean("auto", false)
        set(v) = sp.edit().putBoolean("auto", v).apply()
    var dernierResultat: String
        get() = sp.getString("dernier", "Aucun envoi pour l'instant.") ?: ""
        set(v) = sp.edit().putString("dernier", v).apply()
}

object Synchro {
    private const val TRAVAIL_AUTO = "envoi-auto"

    /** Lit Santé Connect puis envoie les totaux par jour au script Google. Renvoie un message lisible. */
    suspend fun envoyer(context: Context, nbJours: Int): String {
        val r = Reglages(context)
        require(r.adresse.startsWith("https://")) { "Adresse du script manquante." }
        val zone = ZoneId.systemDefault()
        val jours = LectureSante(context).joursRecents(nbJours, zone).filterNot { it.estVide() }
        if (jours.isEmpty()) return "Rien à envoyer : aucune donnée dans Santé Connect sur $nbJours jours."

        val liste = JSONArray()
        for (j in jours) {
            val o = JSONObject().put("date", j.date.toString())
            j.poids?.let { o.put("poids", it) }
            j.calories?.let { o.put("calories", it) }
            j.proteines?.let { o.put("proteines", it) }
            j.glucides?.let { o.put("glucides", it) }
            j.lipides?.let { o.put("lipides", it) }
            j.fibres?.let { o.put("fibres", it) }
            j.pas?.let { o.put("pas", it) }
            j.sommeil?.let { o.put("sommeil", it) }
            j.eau?.let { o.put("eau", it) }
            liste.put(o)
        }
        val corps = JSONObject()
            .put("source", "sante-connect-app")
            .put("timezone", zone.id)
            .put("jours", liste)
            .toString()

        val sep = if (r.adresse.contains("?")) "&" else "?"
        val url = r.adresse + sep + "token=" + URLEncoder.encode(r.motDePasse, "UTF-8")
        val reponse = withContext(Dispatchers.IO) { posterJson(url, corps) }
        val json = runCatching { JSONObject(reponse) }.getOrNull()
            ?: error("Réponse inattendue du script (vérifie l'adresse) : ${reponse.take(120)}")
        if (json.optString("status") != "ok") error("Le script a refusé : ${json.optString("message")}")
        return "${jours.size} jour(s) envoyé(s), du ${jours.first().date.format(FR)} au ${jours.last().date.format(FR)}."
    }

    /** Apps Script répond par une redirection : on la suit à la main (en GET) pour lire la réponse. */
    private fun posterJson(adresse: String, corps: String): String {
        var c = URL(adresse).openConnection() as HttpURLConnection
        c.requestMethod = "POST"
        c.instanceFollowRedirects = false
        c.connectTimeout = 20000
        c.readTimeout = 60000
        c.doOutput = true
        c.setRequestProperty("Content-Type", "application/json; charset=utf-8")
        c.outputStream.use { it.write(corps.toByteArray(Charsets.UTF_8)) }
        var code = c.responseCode
        var sauts = 0
        while (code in 300..399 && sauts < 5) {
            val suite = c.getHeaderField("Location") ?: break
            c.disconnect()
            c = URL(suite).openConnection() as HttpURLConnection
            c.instanceFollowRedirects = false
            c.connectTimeout = 20000
            c.readTimeout = 60000
            code = c.responseCode
            sauts++
        }
        val flux = if (code in 200..299) c.inputStream else c.errorStream
        val texte = flux?.bufferedReader()?.use { it.readText() } ?: ""
        c.disconnect()
        if (code !in 200..299) error("Erreur HTTP $code")
        return texte
    }

    fun planifierAuto(context: Context, actif: Boolean) {
        val wm = WorkManager.getInstance(context)
        if (!actif) { wm.cancelUniqueWork(TRAVAIL_AUTO); return }
        val req = PeriodicWorkRequestBuilder<TravailEnvoi>(1, TimeUnit.HOURS)
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
            .setInputData(workDataOf("jours" to 7))
            .build()
        wm.enqueueUniquePeriodicWork(TRAVAIL_AUTO, ExistingPeriodicWorkPolicy.UPDATE, req)
    }

    fun horodater(msg: String): String =
        LocalDateTime.now().format(DateTimeFormatter.ofPattern("dd/MM HH:mm")) + " — " + msg

    private val FR = DateTimeFormatter.ofPattern("dd/MM")
}

/** Tâche de fond lancée par Android (toutes les heures si l'envoi automatique est activé). */
class TravailEnvoi(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        val r = Reglages(applicationContext)
        return try {
            val msg = Synchro.envoyer(applicationContext, inputData.getInt("jours", 7))
            r.dernierResultat = Synchro.horodater(msg)
            Result.success()
        } catch (e: SecurityException) {
            r.dernierResultat = Synchro.horodater(
                "Santé Connect refuse la lecture en arrière-plan. Ouvre l'appli et appuie sur « Envoyer maintenant », " +
                    "ou autorise « Accéder aux données en arrière-plan » dans Santé Connect."
            )
            Result.failure()
        } catch (e: Exception) {
            r.dernierResultat = Synchro.horodater("Échec : ${e.message}")
            if (runAttemptCount < 3) Result.retry() else Result.failure()
        }
    }
}
