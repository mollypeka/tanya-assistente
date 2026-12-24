package com.mollypeka.tanya.device.notif

import android.app.Notification
import android.app.RemoteInput
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.media.AudioManager
import android.media.session.MediaSessionManager
import android.os.Bundle
import android.os.SystemClock
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import android.view.KeyEvent
import org.json.JSONArray
import org.json.JSONObject

/** Ler notificações, tocar nos botões delas (com autorização) e controlar a mídia que está tocando. */
class TanyaNotificationListener : NotificationListenerService() {

    override fun onListenerConnected() {
        atual = this
    }

    override fun onListenerDisconnected() {
        if (atual === this) atual = null
    }

    fun listar(): JSONArray {
        val arr = JSONArray()
        val ativas = try { activeNotifications } catch (e: Exception) { emptyArray<StatusBarNotification>() }
        ativas?.sortedByDescending { it.postTime }?.take(40)?.forEach { sbn ->
            val ex = sbn.notification.extras
            val acoes = JSONArray()
            sbn.notification.actions?.forEachIndexed { i, a ->
                acoes.put(JSONObject().put("indice", i).put("titulo", a.title?.toString() ?: "")
                    .put("resposta", a.remoteInputs?.isNotEmpty() == true))
            }
            arr.put(JSONObject()
                .put("chave", sbn.key)
                .put("app", sbn.packageName)
                .put("titulo", ex.getCharSequence(Notification.EXTRA_TITLE)?.toString() ?: "")
                .put("texto", ex.getCharSequence(Notification.EXTRA_TEXT)?.toString() ?: "")
                .put("quando", sbn.postTime)
                .put("acoes", acoes))
        }
        return arr
    }

    /** Toca no botão [indice] da notificação; se for de resposta, manda [resposta]. */
    fun acionar(chave: String, indice: Int, resposta: String?): Boolean {
        val sbn = activeNotifications?.firstOrNull { it.key == chave } ?: return false
        val acao = sbn.notification.actions?.getOrNull(indice) ?: return false
        return try {
            val inputs = acao.remoteInputs
            if (inputs != null && inputs.isNotEmpty() && resposta != null) {
                val intent = Intent()
                val dados = Bundle()
                inputs.forEach { dados.putCharSequence(it.resultKey, resposta) }
                RemoteInput.addResultsToIntent(inputs, intent, dados)
                acao.actionIntent.send(this, 0, intent)
            } else {
                acao.actionIntent.send()
            }
            true
        } catch (e: Exception) {
            false
        }
    }

    fun dispensar(chave: String) = cancelNotification(chave)

    companion object {
        @Volatile
        var atual: TanyaNotificationListener? = null
            private set

        /** play | pause | toggle | next | previous | stop — funciona com qualquer player. */
        fun midia(context: Context, comando: String): String {
            val mapa = mapOf(
                "play" to KeyEvent.KEYCODE_MEDIA_PLAY, "pause" to KeyEvent.KEYCODE_MEDIA_PAUSE,
                "toggle" to KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE, "next" to KeyEvent.KEYCODE_MEDIA_NEXT,
                "previous" to KeyEvent.KEYCODE_MEDIA_PREVIOUS, "stop" to KeyEvent.KEYCODE_MEDIA_STOP,
            )
            val codigo = mapa[comando.lowercase().trim()] ?: KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE
            val am = context.getSystemService(AudioManager::class.java)
            val agora = SystemClock.uptimeMillis()
            am.dispatchMediaKeyEvent(KeyEvent(agora, agora, KeyEvent.ACTION_DOWN, codigo, 0))
            am.dispatchMediaKeyEvent(KeyEvent(agora, agora, KeyEvent.ACTION_UP, codigo, 0))
            return tocandoAgora(context)
        }

        fun tocandoAgora(context: Context): String = try {
            val msm = context.getSystemService(MediaSessionManager::class.java)
            val sessoes = msm.getActiveSessions(ComponentName(context, TanyaNotificationListener::class.java))
            sessoes.firstOrNull()?.let { c ->
                val m = c.metadata
                val titulo = m?.getString(android.media.MediaMetadata.METADATA_KEY_TITLE) ?: ""
                val artista = m?.getString(android.media.MediaMetadata.METADATA_KEY_ARTIST) ?: ""
                val estado = when (c.playbackState?.state) {
                    android.media.session.PlaybackState.STATE_PLAYING -> "tocando"
                    android.media.session.PlaybackState.STATE_PAUSED -> "pausado"
                    else -> "parado"
                }
                "${c.packageName}: $titulo - $artista ($estado)"
            } ?: "nada tocando"
        } catch (e: SecurityException) {
            "sem acesso às notificações (ative em Ajustes)"
        }
    }
}
