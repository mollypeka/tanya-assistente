package com.mollypeka.tanya.device.mic

import android.Manifest
import android.annotation.SuppressLint
import android.app.Notification
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.os.Build
import android.os.IBinder
import com.mollypeka.tanya.device.TanyaApp
import com.mollypeka.tanya.device.ui.MainActivity
import java.io.BufferedInputStream
import java.io.ByteArrayOutputStream
import java.io.OutputStream
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.net.URLDecoder
import java.util.concurrent.CopyOnWriteArrayList
import kotlin.concurrent.thread

/**
 * "Ouvido" da Tanya: grava o microfone num serviço do tipo microfone (o Android deixa continuar
 * com o celular em outro app) e entrega o som cru (PCM 16 bits, 16 kHz, mono) só em 127.0.0.1:8834,
 * para quem tiver o token da ponte. A Tanya do Termux lê daqui em vez do microfone do Termux.
 */
class MicService : Service() {
    private val clientes = CopyOnWriteArrayList<Pair<Socket, OutputStream>>()
    @Volatile private var rodando = false
    private var servidor: ServerSocket? = null
    private var gravador: AudioRecord? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACAO_PARAR) {
            TanyaApp.instance.prefs.ouvidoLigado = false
            stopSelf()
            return START_NOT_STICKY
        }
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            stopSelf()
            return START_NOT_STICKY
        }
        val abrir = PendingIntent.getActivity(this, 2, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        val parar = PendingIntent.getService(this, 3, Intent(this, MicService::class.java).setAction(ACAO_PARAR),
            PendingIntent.FLAG_IMMUTABLE)
        val notif = Notification.Builder(this, TanyaApp.CANAL_PONTE)
            .setContentTitle("Tanya está ouvindo")
            .setContentText("Ela te escuta mesmo fora do Termux. Toque em Parar para desligar o ouvido.")
            .setSmallIcon(android.R.drawable.ic_btn_speak_now)
            .setContentIntent(abrir)
            .addAction(Notification.Action.Builder(null, "Parar ouvido", parar).build())
            .build()
        try {
            if (Build.VERSION.SDK_INT >= 30) startForeground(2, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
            else startForeground(2, notif)
        } catch (e: Exception) {
            // Android não deixou (o app não estava na tela): o usuário abre o app e liga de novo
            stopSelf()
            return START_NOT_STICKY
        }
        if (!rodando) {
            rodando = true
            atual = this
            thread(name = "tanya-gravar") { gravar() }
            thread(name = "tanya-servir") { servir() }
        }
        return START_STICKY
    }

    override fun onDestroy() {
        rodando = false
        atual = null
        try { servidor?.close() } catch (_: Exception) {}
        clientes.forEach { try { it.first.close() } catch (_: Exception) {} }
        clientes.clear()
        super.onDestroy()
    }

    @SuppressLint("MissingPermission")
    private fun gravar() {
        val minimo = AudioRecord.getMinBufferSize(TAXA, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        // VOICE_RECOGNITION e "não sensível": o Android divide o microfone com os outros apps (Zap, gravador,
        // ligação). Com VOICE_COMMUNICATION o Android trata como chamada e os outros apps ficam sem som.
        val rec = try {
            if (Build.VERSION.SDK_INT >= 30) {
                AudioRecord.Builder()
                    .setAudioSource(MediaRecorder.AudioSource.VOICE_RECOGNITION)
                    .setAudioFormat(AudioFormat.Builder().setSampleRate(TAXA)
                        .setChannelMask(AudioFormat.CHANNEL_IN_MONO).setEncoding(AudioFormat.ENCODING_PCM_16BIT).build())
                    .setBufferSizeInBytes(maxOf(minimo, BLOCO * 8))
                    .setPrivacySensitive(false)
                    .build()
            } else {
                AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, TAXA, AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT, maxOf(minimo, BLOCO * 8))
            }
        } catch (e: Exception) { null }
        if (rec == null || rec.state != AudioRecord.STATE_INITIALIZED) {
            rec?.release()
            stopSelf()
            return
        }
        gravador = rec
        rec.startRecording()
        val buf = ByteArray(BLOCO)
        try {
            while (rodando) {
                val n = rec.read(buf, 0, buf.size)
                if (n <= 0) { Thread.sleep(20); continue }
                for (c in clientes) {
                    try { c.second.write(buf, 0, n) } catch (e: Exception) {
                        clientes.remove(c)
                        try { c.first.close() } catch (_: Exception) {}
                    }
                }
            }
        } finally {
            try { rec.stop() } catch (_: Exception) {}
            rec.release()
            gravador = null
        }
    }

    private fun servir() {
        val s = try { ServerSocket(PORTA, 4, InetAddress.getByName("127.0.0.1")) } catch (e: Exception) { return }
        servidor = s
        while (rodando && !s.isClosed) {
            val so = try { s.accept() } catch (e: Exception) { break }
            thread { atender(so) }
        }
    }

    private fun atender(so: Socket) {
        try {
            so.soTimeout = 5000
            val ent = BufferedInputStream(so.getInputStream())
            val primeira = linha(ent) ?: return so.close()
            var token = ""
            while (true) {
                val l = linha(ent) ?: break
                if (l.isEmpty()) break
                if (l.lowercase().startsWith("x-tanya-token:")) token = l.substringAfter(':').trim()
            }
            val alvo = primeira.split(" ").getOrElse(1) { "" }
            alvo.substringAfter('?', "").split('&').forEach {
                if (it.startsWith("token=")) token = URLDecoder.decode(it.substringAfter('='), "UTF-8")
            }
            val saida = so.getOutputStream()
            if (token.isBlank() || token != TanyaApp.instance.prefs.tokenPonte) {
                saida.write("HTTP/1.1 401 Unauthorized\r\nConnection: close\r\n\r\ntoken invalido\n".toByteArray())
                saida.flush()
                so.close()
                return
            }
            so.soTimeout = 0
            so.tcpNoDelay = true
            saida.write(("HTTP/1.1 200 OK\r\nContent-Type: audio/L16; rate=$TAXA; channels=1\r\n" +
                "X-Formato: s16le-16000-mono\r\nConnection: close\r\n\r\n").toByteArray())
            saida.flush()
            clientes.add(so to saida)
        } catch (e: Exception) {
            try { so.close() } catch (_: Exception) {}
        }
    }

    private fun linha(ent: BufferedInputStream): String? {
        val b = ByteArrayOutputStream()
        while (true) {
            val c = ent.read()
            if (c < 0) return if (b.size() == 0) null else b.toString("UTF-8")
            if (c == '\n'.code) return b.toString("UTF-8").trimEnd('\r')
            b.write(c)
            if (b.size() > 8000) return b.toString("UTF-8")
        }
    }

    companion object {
        const val PORTA = 8834
        const val TAXA = 16000
        const val BLOCO = 1600 // 50 ms
        const val ACAO_PARAR = "com.mollypeka.tanya.device.PARAR_OUVIDO"
        @Volatile var atual: MicService? = null

        /** Só funciona com o app na tela (regra do Android para o microfone). */
        fun iniciar(c: Context) {
            if (c.checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) return
            val i = Intent(c, MicService::class.java)
            try {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) c.startForegroundService(i) else c.startService(i)
            } catch (_: Exception) {}
        }

        fun parar(c: Context) {
            c.stopService(Intent(c, MicService::class.java))
        }
    }
}
