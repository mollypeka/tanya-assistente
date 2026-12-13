package com.mollypeka.tanya.device.routines

import android.content.Context
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import com.mollypeka.tanya.device.TanyaApp
import java.util.Calendar
import java.util.concurrent.TimeUnit

/**
 * Nível 3: roda as rotinas no horário (o WorkManager acorda a cada 15 minutos).
 * Cada rotina passa pelo mesmo agente, então ações importantes ainda pedem confirmação por notificação.
 */
class RoutineWorker(ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {
    override suspend fun doWork(): Result {
        val app = TanyaApp.instance
        if (app.prefs.nivelAutonomia < 3) return Result.success()
        val agora = Calendar.getInstance()
        val dia = agora.get(Calendar.DAY_OF_WEEK).toString()
        val minutosAgora = agora.get(Calendar.HOUR_OF_DAY) * 60 + agora.get(Calendar.MINUTE)
        val dao = app.db.rotinas()
        for (r in dao.ativas()) {
            if (!r.dias.contains(dia)) continue
            val alvo = r.hora * 60 + r.minuto
            val jaHoje = r.ultimaExecucao > 0 && Calendar.getInstance().apply { timeInMillis = r.ultimaExecucao }
                .get(Calendar.DAY_OF_YEAR) == agora.get(Calendar.DAY_OF_YEAR)
            if (!jaHoje && minutosAgora in alvo..(alvo + 20)) {
                if (app.runner.iniciar(r.objetivo, rotina = true)) {
                    dao.atualizar(r.copy(ultimaExecucao = System.currentTimeMillis()))
                }
            }
        }
        return Result.success()
    }

    companion object {
        fun agendar(c: Context) {
            WorkManager.getInstance(c).enqueueUniquePeriodicWork(
                "tanya-rotinas", ExistingPeriodicWorkPolicy.KEEP,
                PeriodicWorkRequestBuilder<RoutineWorker>(15, TimeUnit.MINUTES).build(),
            )
        }
    }
}
