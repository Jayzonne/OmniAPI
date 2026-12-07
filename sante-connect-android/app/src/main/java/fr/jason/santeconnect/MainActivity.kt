package fr.jason.santeconnect

import android.content.Intent
import android.graphics.Color
import android.graphics.Typeface
import android.net.Uri
import android.os.Bundle
import android.text.InputType
import android.view.View
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.Switch
import android.widget.TextView
import androidx.activity.ComponentActivity
import androidx.activity.result.ActivityResultLauncher
import androidx.health.connect.client.HealthConnectClient
import androidx.health.connect.client.PermissionController
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {

    private lateinit var reglages: Reglages
    private lateinit var champAdresse: EditText
    private lateinit var champMotDePasse: EditText
    private lateinit var etatAcces: TextView
    private lateinit var dernier: TextView
    private lateinit var boutonEnvoyer: Button
    private lateinit var interrupteurAuto: Switch
    private lateinit var demandeAcces: ActivityResultLauncher<Set<String>>

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        reglages = Reglages(this)
        demandeAcces = registerForActivityResult(
            PermissionController.createRequestPermissionResultContract()
        ) { rafraichir() }
        setContentView(construireEcran())
    }

    override fun onResume() {
        super.onResume()
        rafraichir()
    }

    private fun construireEcran(): View {
        val dp = resources.displayMetrics.density
        val col = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding((20 * dp).toInt(), (28 * dp).toInt(), (20 * dp).toInt(), (28 * dp).toInt())
        }
        fun titre(t: String, taille: Float = 15f) = TextView(this).apply {
            text = t; textSize = taille; setTypeface(typeface, Typeface.BOLD)
            setPadding(0, (18 * dp).toInt(), 0, (6 * dp).toInt())
        }
        fun texte(t: String) = TextView(this).apply { text = t; textSize = 14f; setTextColor(Color.DKGRAY) }

        col.addView(titre("Santé Connect → Google Sheet", 22f))
        col.addView(texte("Envoie chaque jour ton poids, tes calories, tes macros, tes pas, ton sommeil et ton eau vers l'onglet Suivi V2."))

        col.addView(titre("1. Adresse du script"))
        champAdresse = EditText(this).apply {
            hint = "https://script.google.com/macros/s/…/exec"
            inputType = InputType.TYPE_TEXT_VARIATION_URI
            setText(reglages.adresse)
        }
        col.addView(champAdresse)
        champMotDePasse = EditText(this).apply {
            hint = "Mot de passe (TOKEN du script)"
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD
            setText(reglages.motDePasse)
        }
        col.addView(champMotDePasse)

        col.addView(titre("2. Accès à Santé Connect"))
        etatAcces = texte("…")
        col.addView(etatAcces)
        col.addView(Button(this).apply {
            text = "Autoriser l'accès"
            setOnClickListener { demanderAcces() }
        })

        col.addView(titre("3. Envoi"))
        boutonEnvoyer = Button(this).apply {
            text = "Envoyer maintenant (60 derniers jours)"
            setOnClickListener { envoyerMaintenant() }
        }
        col.addView(boutonEnvoyer)
        interrupteurAuto = Switch(this).apply {
            text = "Envoi automatique toutes les heures"
            textSize = 15f
            isChecked = reglages.auto
            setPadding(0, (12 * dp).toInt(), 0, (12 * dp).toInt())
            setOnCheckedChangeListener { _, actif ->
                enregistrerChamps()
                reglages.auto = actif
                Synchro.planifierAuto(this@MainActivity, actif)
            }
        }
        col.addView(interrupteurAuto)

        col.addView(titre("Dernier envoi"))
        dernier = texte(reglages.dernierResultat)
        col.addView(dernier)

        return ScrollView(this).apply { addView(col) }
    }

    private fun enregistrerChamps() {
        reglages.adresse = champAdresse.text.toString()
        reglages.motDePasse = champMotDePasse.text.toString()
    }

    private fun demanderAcces() {
        when (LectureSante.statut(this)) {
            HealthConnectClient.SDK_AVAILABLE ->
                demandeAcces.launch(LectureSante(this).permissionsADemander())
            HealthConnectClient.SDK_UNAVAILABLE_PROVIDER_UPDATE_REQUIRED ->
                startActivity(Intent(Intent.ACTION_VIEW,
                    Uri.parse("market://details?id=com.google.android.apps.healthdata")))
            else -> etatAcces.text = "Santé Connect n'est pas disponible sur ce téléphone."
        }
    }

    private fun envoyerMaintenant() {
        enregistrerChamps()
        boutonEnvoyer.isEnabled = false
        dernier.text = "Envoi en cours…"
        lifecycleScope.launch {
            val msg = try {
                Synchro.envoyer(this@MainActivity, 60)
            } catch (e: Exception) {
                "Échec : ${e.message}"
            }
            reglages.dernierResultat = Synchro.horodater(msg)
            dernier.text = reglages.dernierResultat
            boutonEnvoyer.isEnabled = true
        }
    }

    private fun rafraichir() {
        if (!::dernier.isInitialized) return
        dernier.text = reglages.dernierResultat
        if (LectureSante.statut(this) != HealthConnectClient.SDK_AVAILABLE) {
            etatAcces.text = "Santé Connect doit être installé ou mis à jour (bouton ci-dessous)."
            return
        }
        lifecycleScope.launch {
            val lecture = LectureSante(this@MainActivity)
            val accordees = lecture.permissionsAccordees()
            val voulues = lecture.permissionsADemander()
            val donnees = LectureSante.PERMISSIONS_DONNEES.count { it in accordees }
            val lignes = mutableListOf("Données autorisées : $donnees / ${LectureSante.PERMISSIONS_DONNEES.size}")
            if (LectureSante.PERM_ARRIERE_PLAN in voulues)
                lignes += "Lecture en arrière-plan : " + if (LectureSante.PERM_ARRIERE_PLAN in accordees) "oui" else "non"
            else
                lignes += "Lecture en arrière-plan : non proposée par ce téléphone (l'envoi auto ne marchera qu'appli ouverte)"
            if (LectureSante.PERM_HISTORIQUE in voulues)
                lignes += "Historique de plus de 30 jours : " + if (LectureSante.PERM_HISTORIQUE in accordees) "oui" else "non"
            etatAcces.text = lignes.joinToString("\n")
        }
    }
}
