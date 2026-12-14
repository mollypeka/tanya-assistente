package com.mollypeka.tanya.device.device

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.Uri
import android.os.BatteryManager
import android.os.Build
import android.os.Environment
import android.os.StatFs
import android.provider.Settings
import com.mollypeka.tanya.device.agent.Texto
import org.json.JSONObject

/** Informações do aparelho e atalhos oficiais do Android (intents). */
object Aparelho {

    fun info(c: Context): JSONObject {
        val bm = c.getSystemService(BatteryManager::class.java)
        val st = StatFs(Environment.getDataDirectory().path)
        val cm = c.getSystemService(ConnectivityManager::class.java)
        val caps = cm.getNetworkCapabilities(cm.activeNetwork)
        val rede = when {
            caps == null -> "sem internet"
            caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) -> "Wi-Fi"
            caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) -> "dados móveis"
            else -> "outra"
        }
        val m = c.resources.displayMetrics
        return JSONObject()
            .put("modelo", "${Build.MANUFACTURER} ${Build.MODEL}")
            .put("android", Build.VERSION.RELEASE)
            .put("sdk", Build.VERSION.SDK_INT)
            .put("bateria", bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY))
            .put("carregando", bm.isCharging)
            .put("armazenamento_livre_gb", "%.1f".format(st.availableBytes / 1e9))
            .put("armazenamento_total_gb", "%.1f".format(st.totalBytes / 1e9))
            .put("rede", rede)
            .put("tela", "${m.widthPixels}x${m.heightPixels}")
    }

    /** Apps que dá para abrir: nome -> pacote. */
    fun apps(c: Context): Map<String, String> {
        val pm = c.packageManager
        val intent = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        @Suppress("DEPRECATION")
        return pm.queryIntentActivities(intent, 0).associate {
            it.loadLabel(pm).toString() to it.activityInfo.packageName
        }
    }

    /** Abre um app pelo nome ("whatsapp", "câmera") ou pacote. Devolve o pacote aberto ou null. */
    fun abrirApp(c: Context, nome: String): String? {
        val pm = c.packageManager
        val pacote = if (nome.contains('.') && pm.getLaunchIntentForPackage(nome.trim()) != null) nome.trim() else {
            val alvo = Texto.semAcento(nome.trim())
            val todos = apps(c)
            todos.entries.firstOrNull { Texto.semAcento(it.key) == alvo }?.value
                ?: todos.entries.firstOrNull { Texto.semAcento(it.key).contains(alvo) }?.value
                ?: todos.entries.firstOrNull { it.value.lowercase().contains(alvo.replace(" ", "")) }?.value
        } ?: return null
        val intent = pm.getLaunchIntentForPackage(pacote) ?: return null
        c.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED))
        return pacote
    }

    fun abrirUrl(c: Context, url: String, pacote: String? = null): Boolean = try {
        val i = Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        if (pacote != null && isInstalado(c, pacote)) i.setPackage(pacote)
        c.startActivity(i)
        true
    } catch (e: ActivityNotFoundException) {
        false
    }

    fun isInstalado(c: Context, pacote: String): Boolean = try {
        c.packageManager.getPackageInfo(pacote, 0)
        true
    } catch (e: PackageManager.NameNotFoundException) {
        false
    }

    private val TELAS = mapOf(
        "wifi" to Settings.ACTION_WIFI_SETTINGS, "bluetooth" to Settings.ACTION_BLUETOOTH_SETTINGS,
        "bateria" to Settings.ACTION_BATTERY_SAVER_SETTINGS, "tela" to Settings.ACTION_DISPLAY_SETTINGS,
        "som" to Settings.ACTION_SOUND_SETTINGS, "apps" to Settings.ACTION_APPLICATION_SETTINGS,
        "localizacao" to Settings.ACTION_LOCATION_SOURCE_SETTINGS, "dados" to Settings.ACTION_DATA_USAGE_SETTINGS,
        "rede" to Settings.ACTION_WIRELESS_SETTINGS, "notificacoes" to "android.settings.NOTIFICATION_SETTINGS",
        "armazenamento" to Settings.ACTION_INTERNAL_STORAGE_SETTINGS, "seguranca" to Settings.ACTION_SECURITY_SETTINGS,
        "acessibilidade" to Settings.ACTION_ACCESSIBILITY_SETTINGS, "data" to Settings.ACTION_DATE_SETTINGS,
        "idioma" to Settings.ACTION_LOCALE_SETTINGS, "nfc" to Settings.ACTION_NFC_SETTINGS,
        "papel de parede" to Intent.ACTION_SET_WALLPAPER, "tudo" to Settings.ACTION_SETTINGS,
    )

    fun abrirConfig(c: Context, tela: String): Boolean {
        val alvo = Texto.semAcento(tela.trim())
        val acao = TELAS.entries.firstOrNull { alvo.contains(Texto.semAcento(it.key)) }?.value ?: Settings.ACTION_SETTINGS
        return try {
            c.startActivity(Intent(acao).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            true
        } catch (e: ActivityNotFoundException) {
            c.startActivity(Intent(Settings.ACTION_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            false
        }
    }
}
