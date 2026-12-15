package com.mollypeka.tanya.device

import android.app.Application
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.os.Build
import com.mollypeka.tanya.device.agent.TaskRunner
import com.mollypeka.tanya.device.data.AppDatabase
import com.mollypeka.tanya.device.routines.RoutineWorker
import java.security.SecureRandom

class TanyaApp : Application() {
    lateinit var db: AppDatabase
        private set
    lateinit var prefs: Prefs
        private set
    lateinit var runner: TaskRunner
        private set

    override fun onCreate() {
        super.onCreate()
        instance = this
        prefs = Prefs(this)
        db = AppDatabase.get(this)
        runner = TaskRunner(this)
        criarCanais()
        RoutineWorker.agendar(this)
    }

    private fun criarCanais() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val nm = getSystemService(NotificationManager::class.java)
            nm.createNotificationChannel(
                NotificationChannel(CANAL_PONTE, "Ponte com a Tanya", NotificationManager.IMPORTANCE_LOW)
            )
            nm.createNotificationChannel(
                NotificationChannel(CANAL_CONFIRMAR, "Confirmações da Tanya", NotificationManager.IMPORTANCE_HIGH)
            )
        }
    }

    companion object {
        const val CANAL_PONTE = "ponte"
        const val CANAL_CONFIRMAR = "confirmar"
        lateinit var instance: TanyaApp
            private set
    }
}

/** Ajustes do app (guardados no aparelho). */
class Prefs(context: Context) {
    private val sp = context.getSharedPreferences("tanya", Context.MODE_PRIVATE)

    var geminiKey: String
        get() = sp.getString("gemini_key", "") ?: ""
        set(v) = sp.edit().putString("gemini_key", v.trim()).apply()

    /** Reserva quando o Gemini bate o limite grátis (Groq: llama 4 scout enxerga imagens). */
    var groqKey: String
        get() = sp.getString("groq_key", "") ?: ""
        set(v) = sp.edit().putString("groq_key", v.trim()).apply()

    /** Chat: ela também fala as respostas em voz alta? */
    var chatVoz: Boolean
        get() = sp.getBoolean("chat_voz", true)
        set(v) = sp.edit().putBoolean("chat_voz", v).apply()

    /** Voz da Tanya no app quando o Termux está desligado (Fish Audio). */
    var fishKey: String
        get() = sp.getString("fish_key", "") ?: ""
        set(v) = sp.edit().putString("fish_key", v.trim()).apply()

    var fishVoz: String
        get() = sp.getString("fish_voz", "f8c62d0d4fae46f8b44ab141e990a7e2") ?: ""
        set(v) = sp.edit().putString("fish_voz", v.trim()).apply()

    var fishModelo: String
        get() = sp.getString("fish_modelo", "s3-pro-free") ?: "s3-pro-free"
        set(v) = sp.edit().putString("fish_modelo", v.trim()).apply()

    var openrouterKey: String
        get() = sp.getString("openrouter_key", "") ?: ""
        set(v) = sp.edit().putString("openrouter_key", v.trim()).apply()

    var modelo: String
        get() = sp.getString("modelo", "gemini-3.5-flash-lite") ?: "gemini-3.5-flash-lite"
        set(v) = sp.edit().putString("modelo", v.trim()).apply()

    /** 1 = assistido, 2 = autonomia controlada, 3 = rotinas autorizadas */
    var nivelAutonomia: Int
        get() = sp.getInt("nivel", 1)
        set(v) = sp.edit().putInt("nivel", v.coerceIn(1, 3)).apply()

    val tokenPonte: String
        get() {
            var t = sp.getString("token", null)
            if (t == null) {
                val bytes = ByteArray(12).also { SecureRandom().nextBytes(it) }
                t = bytes.joinToString("") { "%02x".format(it) }
                sp.edit().putString("token", t).apply()
            }
            return t
        }

    /** O "ouvido" (microfone fora do Termux) fica ligado? */
    var ouvidoLigado: Boolean
        get() = sp.getBoolean("ouvido", true)
        set(v) = sp.edit().putBoolean("ouvido", v).apply()

    fun novoToken() {
        sp.edit().remove("token").apply()
    }

    /** Ações que você já autorizou no nível 2 (ex.: "open_app", "media"). */
    var autorizadas: Set<String>
        get() = sp.getStringSet("autorizadas", setOf("open_app", "open_url", "open_settings", "media", "back",
            "home", "wait", "ui_scroll", "device_info")) ?: emptySet()
        set(v) = sp.edit().putStringSet("autorizadas", v).apply()
}
