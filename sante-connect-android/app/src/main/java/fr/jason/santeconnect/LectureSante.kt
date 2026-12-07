package fr.jason.santeconnect

import android.content.Context
import androidx.health.connect.client.HealthConnectClient
import androidx.health.connect.client.HealthConnectFeatures
import androidx.health.connect.client.permission.HealthPermission
import androidx.health.connect.client.records.HydrationRecord
import androidx.health.connect.client.records.NutritionRecord
import androidx.health.connect.client.records.Record
import androidx.health.connect.client.records.SleepSessionRecord
import androidx.health.connect.client.records.StepsRecord
import androidx.health.connect.client.records.WeightRecord
import androidx.health.connect.client.request.AggregateGroupByPeriodRequest
import androidx.health.connect.client.request.ReadRecordsRequest
import androidx.health.connect.client.time.TimeRangeFilter
import java.time.Duration
import java.time.LocalDate
import java.time.Period
import java.time.ZoneId
import kotlin.math.roundToInt
import kotlin.reflect.KClass

/**
 * Lit Santé Connect avec la bibliothèque officielle de Google (androidx.health.connect)
 * et calcule un total par jour. Santé Connect fusionne lui-même les sources
 * (Samsung Health, MyFitnessPal, Withings…) pour les pas, les calories et les macros.
 */
class LectureSante(context: Context) {

    private val client = HealthConnectClient.getOrCreate(context)

    companion object {
        val PERMISSIONS_DONNEES: Set<String> = setOf(
            HealthPermission.getReadPermission(WeightRecord::class),
            HealthPermission.getReadPermission(NutritionRecord::class),
            HealthPermission.getReadPermission(StepsRecord::class),
            HealthPermission.getReadPermission(SleepSessionRecord::class),
            HealthPermission.getReadPermission(HydrationRecord::class),
        )
        const val PERM_ARRIERE_PLAN = HealthPermission.PERMISSION_READ_HEALTH_DATA_IN_BACKGROUND
        const val PERM_HISTORIQUE = HealthPermission.PERMISSION_READ_HEALTH_DATA_HISTORY

        fun statut(context: Context): Int = HealthConnectClient.getSdkStatus(context)

        private val TYPES_EVEIL = setOf(
            SleepSessionRecord.STAGE_TYPE_AWAKE,
            SleepSessionRecord.STAGE_TYPE_AWAKE_IN_BED,
            SleepSessionRecord.STAGE_TYPE_OUT_OF_BED,
        )
    }

    /** Toutes les permissions à demander, selon ce que la version de Santé Connect du téléphone sait faire. */
    fun permissionsADemander(): Set<String> {
        val p = PERMISSIONS_DONNEES.toMutableSet()
        val f = client.features
        if (f.getFeatureStatus(HealthConnectFeatures.FEATURE_READ_HEALTH_DATA_IN_BACKGROUND) ==
            HealthConnectFeatures.FEATURE_STATUS_AVAILABLE
        ) p += PERM_ARRIERE_PLAN
        if (f.getFeatureStatus(HealthConnectFeatures.FEATURE_READ_HEALTH_DATA_HISTORY) ==
            HealthConnectFeatures.FEATURE_STATUS_AVAILABLE
        ) p += PERM_HISTORIQUE
        return p
    }

    suspend fun permissionsAccordees(): Set<String> =
        client.permissionController.getGrantedPermissions()

    /** Un total par jour, du plus ancien au plus récent, pour les [nbJours] derniers jours (aujourd'hui compris). */
    suspend fun joursRecents(nbJours: Int, zone: ZoneId = ZoneId.systemDefault()): List<Jour> {
        val accordees = permissionsAccordees()
        fun peutLire(type: KClass<out Record>) = HealthPermission.getReadPermission(type) in accordees

        val aujourdhui = LocalDate.now(zone)
        val debut = aujourdhui.minusDays((nbJours - 1).toLong())
        val jours = linkedMapOf<LocalDate, Jour>()
        var d = debut
        while (!d.isAfter(aujourdhui)) { jours[d] = Jour(d); d = d.plusDays(1) }

        val plage = TimeRangeFilter.between(debut.atStartOfDay(), aujourdhui.plusDays(1).atStartOfDay())

        // 1) Calories, macros, pas et eau : totaux par jour calculés par Santé Connect (sans doublons entre applis)
        val metriques = buildSet {
            if (peutLire(NutritionRecord::class)) addAll(listOf(
                NutritionRecord.ENERGY_TOTAL, NutritionRecord.PROTEIN_TOTAL,
                NutritionRecord.TOTAL_CARBOHYDRATE_TOTAL, NutritionRecord.TOTAL_FAT_TOTAL,
                NutritionRecord.DIETARY_FIBER_TOTAL,
            ))
            if (peutLire(StepsRecord::class)) add(StepsRecord.COUNT_TOTAL)
            if (peutLire(HydrationRecord::class)) add(HydrationRecord.VOLUME_TOTAL)
        }
        if (metriques.isNotEmpty()) {
            val groupes = client.aggregateGroupByPeriod(
                AggregateGroupByPeriodRequest(metriques, plage, Period.ofDays(1))
            )
            for (g in groupes) {
                val j = jours[g.startTime.toLocalDate()] ?: continue
                val r = g.result
                r[NutritionRecord.ENERGY_TOTAL]?.let { j.calories = it.inKilocalories.roundToInt() }
                r[NutritionRecord.PROTEIN_TOTAL]?.let { j.proteines = it.inGrams.roundToInt() }
                r[NutritionRecord.TOTAL_CARBOHYDRATE_TOTAL]?.let { j.glucides = it.inGrams.roundToInt() }
                r[NutritionRecord.TOTAL_FAT_TOTAL]?.let { j.lipides = it.inGrams.roundToInt() }
                r[NutritionRecord.DIETARY_FIBER_TOTAL]?.let { j.fibres = it.inGrams.roundToInt() }
                r[StepsRecord.COUNT_TOTAL]?.let { j.pas = it }
                r[HydrationRecord.VOLUME_TOTAL]?.let { j.eau = arrondi(it.inLiters, 2) }
            }
        }

        // 2) Poids : la première pesée de la journée (poids du matin)
        if (peutLire(WeightRecord::class)) {
            val pesees = lireTout(WeightRecord::class, plage).sortedBy { it.time }
            for (p in pesees) {
                val j = jours[p.time.atZone(zone).toLocalDate()] ?: continue
                if (j.poids == null) j.poids = arrondi(p.weight.inKilograms, 2)
            }
        }

        // 3) Sommeil : rattaché au jour du réveil, temps d'éveil retiré
        if (peutLire(SleepSessionRecord::class)) {
            val plageSommeil = TimeRangeFilter.between(
                debut.minusDays(1).atStartOfDay(), aujourdhui.plusDays(1).atStartOfDay()
            )
            val nuits = lireTout(SleepSessionRecord::class, plageSommeil)
            val parJour = nuits.groupBy { it.endTime.atZone(zone).toLocalDate() }
            for ((jourReveil, sessions) in parJour) {
                val j = jours[jourReveil] ?: continue
                j.sommeil = arrondi(dureeSansDoublon(sessions).toMinutes() / 60.0, 2)
            }
        }

        return jours.values.toList()
    }

    /** Si deux applis enregistrent la même nuit, on ne la compte qu'une fois (la plus longue). Les siestes s'ajoutent. */
    private fun dureeSansDoublon(sessions: List<SleepSessionRecord>): Duration {
        var total = Duration.ZERO
        var groupeFin: java.time.Instant? = null
        var meilleur = Duration.ZERO
        for (s in sessions.sortedBy { it.startTime }) {
            val duree = dureeDormie(s)
            if (groupeFin != null && s.startTime.isBefore(groupeFin)) {
                if (duree > meilleur) meilleur = duree
                if (s.endTime.isAfter(groupeFin)) groupeFin = s.endTime
            } else {
                total += meilleur
                meilleur = duree
                groupeFin = s.endTime
            }
        }
        return total + meilleur
    }

    private fun dureeDormie(s: SleepSessionRecord): Duration {
        val eveil = s.stages.filter { it.stage in TYPES_EVEIL }
            .fold(Duration.ZERO) { acc, st -> acc + Duration.between(st.startTime, st.endTime) }
        return Duration.between(s.startTime, s.endTime) - eveil
    }

    private suspend fun <T : Record> lireTout(type: KClass<T>, plage: TimeRangeFilter): List<T> {
        val tout = mutableListOf<T>()
        var page: String? = null
        do {
            val rep = client.readRecords(ReadRecordsRequest(type, plage, pageToken = page))
            tout += rep.records
            page = rep.pageToken
        } while (!page.isNullOrEmpty())
        return tout
    }

    private fun arrondi(v: Double, decimales: Int): Double {
        var f = 1.0
        repeat(decimales) { f *= 10 }
        return Math.round(v * f) / f
    }
}

data class Jour(
    val date: LocalDate,
    var poids: Double? = null,
    var calories: Int? = null,
    var proteines: Int? = null,
    var glucides: Int? = null,
    var lipides: Int? = null,
    var fibres: Int? = null,
    var pas: Long? = null,
    var sommeil: Double? = null,
    var eau: Double? = null,
) {
    fun estVide() = listOf(poids, calories, proteines, glucides, lipides, fibres, pas, sommeil, eau).all { it == null }
}
