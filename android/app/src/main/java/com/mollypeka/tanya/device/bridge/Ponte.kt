package com.mollypeka.tanya.device.bridge

import android.app.Notification
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.util.Base64
import com.mollypeka.tanya.device.TanyaApp
import com.mollypeka.tanya.device.access.TanyaAccessibility
import com.mollypeka.tanya.device.agent.Acao
import com.mollypeka.tanya.device.access.Tela
import com.mollypeka.tanya.device.capture.CaptureService
import com.mollypeka.tanya.device.capture.Print
import com.mollypeka.tanya.device.device.Aparelho
import com.mollypeka.tanya.device.notif.TanyaNotificationListener
import com.mollypeka.tanya.device.ui.MainActivity
import com.mollypeka.tanya.device.wallpaper.Papel
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedInputStream
import java.io.ByteArrayOutputStream
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.net.URLDecoder

/**
 * Ponte local (só 127.0.0.1) para a Tanya do Termux mandar tarefas e ver o andamento.
 * Toda chamada precisa do token (cabeçalho X-Tanya-Token ou ?token=...).
 */
class BridgeService : Service() {
    private val escopo = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var servidor: ServerSocket? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val abrir = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        val notif = Notification.Builder(this, TanyaApp.CANAL_PONTE)
            .setContentTitle("Tanya Device ligado")
            .setContentText("A Tanya pode controlar o celular quando você pedir")
            .setSmallIcon(android.R.drawable.ic_menu_manage)
            .setContentIntent(abrir)
            .addAction(Notification.Action.Builder(null, "Parar tarefa", ActionReceiver.pi(this, -1, "parar")).build())
            .build()
        if (Build.VERSION.SDK_INT >= 34) startForeground(1, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
        else startForeground(1, notif)
        if (servidor == null) escopo.launch { servir() }
        return START_STICKY
    }

    override fun onDestroy() {
        servidor?.close()
        escopo.cancel()
        super.onDestroy()
    }

    private fun servir() {
        val s = ServerSocket(PORTA, 16, InetAddress.getByName("127.0.0.1"))
        servidor = s
        while (!s.isClosed) {
            val cliente = try { s.accept() } catch (e: Exception) { break }
            escopo.launch { atender(cliente) }
        }
    }

    private fun atender(sock: Socket) {
        sock.use { so ->
            so.soTimeout = 30_000
            val ent = BufferedInputStream(so.getInputStream())
            val linha = lerLinha(ent) ?: return
            val partes = linha.split(" ")
            if (partes.size < 2) return
            val metodo = partes[0]
            val alvo = partes[1]
            val cab = mutableMapOf<String, String>()
            while (true) {
                val l = lerLinha(ent) ?: break
                if (l.isEmpty()) break
                val i = l.indexOf(':')
                if (i > 0) cab[l.substring(0, i).trim().lowercase()] = l.substring(i + 1).trim()
            }
            val tam = cab["content-length"]?.toIntOrNull() ?: 0
            val corpo = if (tam > 0) ByteArray(tam).also { b ->
                var lidos = 0
                while (lidos < tam) { val n = ent.read(b, lidos, tam - lidos); if (n < 0) break; lidos += n }
            }.toString(Charsets.UTF_8) else ""
            val caminho = alvo.substringBefore('?')
            val query = alvo.substringAfter('?', "").split('&').filter { it.contains('=') }
                .associate { URLDecoder.decode(it.substringBefore('='), "UTF-8") to URLDecoder.decode(it.substringAfter('='), "UTF-8") }
            val token = cab["x-tanya-token"] ?: query["token"] ?: ""
            val (codigo, resposta) = if (token != TanyaApp.instance.prefs.tokenPonte) {
                401 to JSONObject().put("erro", "token inválido: copie o token no app Tanya Device > Ajustes")
            } else try {
                rotear(metodo, caminho, if (corpo.isNotBlank()) JSONObject(corpo) else JSONObject(), query)
            } catch (e: Exception) {
                500 to JSONObject().put("erro", e.message ?: e.toString())
            }
            val bytes = resposta.toString().toByteArray()
            val saida = so.getOutputStream()
            saida.write(("HTTP/1.1 $codigo OK\r\nContent-Type: application/json; charset=utf-8\r\n" +
                "Content-Length: ${bytes.size}\r\nConnection: close\r\n\r\n").toByteArray())
            saida.write(bytes)
            saida.flush()
        }
    }

    private fun lerLinha(ent: BufferedInputStream): String? {
        val b = ByteArrayOutputStream()
        while (true) {
            val c = ent.read()
            if (c < 0) return if (b.size() == 0) null else b.toString("UTF-8")
            if (c == '\n'.code) return b.toString("UTF-8").trimEnd('\r')
            b.write(c)
            if (b.size() > 16_000) return b.toString("UTF-8")
        }
    }

    private fun rotear(metodo: String, caminho: String, corpo: JSONObject, q: Map<String, String>): Pair<Int, JSONObject> {
        val app = TanyaApp.instance
        val runner = app.runner
        return when ("$metodo $caminho") {
            "GET /status" -> 200 to JSONObject()
                .put("versao", app.packageManager.getPackageInfo(app.packageName, 0).versionName)
                .put("acessibilidade", TanyaAccessibility.atual != null)
                .put("notificacoes", TanyaNotificationListener.atual != null)
                .put("captura", CaptureService.atual != null || (TanyaAccessibility.atual != null && Build.VERSION.SDK_INT >= 30))
                .put("nivel", app.prefs.nivelAutonomia)
                .put("gemini", app.prefs.geminiKey.isNotBlank())
                .put("tarefa", runner.estado.value.json())
            "POST /task" -> {
                val obj = corpo.optString("objetivo")
                if (obj.isBlank()) 400 to JSONObject().put("erro", "faltou o objetivo")
                else if (!runner.iniciar(obj, corpo.optBoolean("aprender"))) 409 to JSONObject().put("erro", "já tem uma tarefa rodando")
                else 200 to JSONObject().put("ok", true)
            }
            "GET /task" -> 200 to runner.estado.value.json()
            "POST /stop" -> { runner.parar(); 200 to JSONObject().put("ok", true) }
            "POST /confirm" -> 200 to JSONObject().put("ok", runner.responder(corpo.optInt("id"), corpo.optString("resposta")))
            "GET /screen" -> {
                val t = TanyaAccessibility.atual?.tela() ?: Tela("", emptyList())
                200 to JSONObject().put("app", t.pacote).put("resumo", t.resumo(200))
            }
            "GET /screenshot" -> {
                val png = runBlocking { Print.png() }
                if (png == null) 503 to JSONObject().put("erro", "sem captura (ative a acessibilidade ou autorize a captura)")
                else 200 to JSONObject().put("png_base64", Base64.encodeToString(png, Base64.NO_WRAP))
            }
            "POST /action" -> {
                val a = Acao.de(corpo)
                val t = TanyaAccessibility.atual?.tela() ?: Tela("", emptyList())
                val r = runBlocking { runner.agir(a, t) }
                if (r == null) 200 to JSONObject().put("ok", false).put("mensagem", "não autorizado")
                else 200 to JSONObject().put("ok", r.first).put("mensagem", r.second)
            }
            "GET /notifications" -> 200 to JSONObject().put("lista", TanyaNotificationListener.atual?.listar() ?: JSONArray())
            "POST /media" -> 200 to JSONObject().put("estado", TanyaNotificationListener.midia(app, corpo.optString("comando", "toggle")))
            "GET /device" -> 200 to Aparelho.info(app)
            "GET /skills" -> 200 to JSONObject().put("lista", JSONArray().apply {
                runBlocking { app.db.habilidades().lista() }.forEach { h ->
                    put(JSONObject().put("caminho", h.caminho).put("nome", h.nome).put("objetivo", h.objetivo)
                        .put("sucessos", h.sucessos).put("falhas", h.falhas).put("precisa_revalidar", h.precisaRevalidar)
                        .put("ultima_validacao", h.ultimaValidacao).put("nativa", h.nativa))
                }
            })
            "POST /skills/test" -> {
                val h = runBlocking { app.db.habilidades().pegar(corpo.optString("caminho")) }
                if (h == null) 404 to JSONObject().put("erro", "não conheço essa habilidade")
                else if (!runner.iniciar(h.objetivo)) 409 to JSONObject().put("erro", "já tem uma tarefa rodando")
                else 200 to JSONObject().put("ok", true)
            }
            "GET /wallpapers" -> 200 to JSONObject()
                .put("candidatas", JSONArray(Papel.candidatas(app).map { it.path }))
                .put("historico", JSONArray().apply {
                    runBlocking { app.db.papeis().lista() }.forEach {
                        put(JSONObject().put("arquivo", it.arquivo).put("tela", it.tela).put("estilo", it.estilo)
                            .put("favorito", it.favorito).put("quando", it.aplicadoEm))
                    }
                })
            else -> 404 to JSONObject().put("erro", "rota desconhecida: $metodo $caminho")
        }
    }

    companion object {
        const val PORTA = 8833

        fun iniciar(c: Context) {
            val i = Intent(c, BridgeService::class.java)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) c.startForegroundService(i) else c.startService(i)
        }
    }
}

/** Botões das notificações: Sim / Não / Parar tarefa. */
class ActionReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val runner = TanyaApp.instance.runner
        when (val r = intent.getStringExtra("resposta")) {
            "parar" -> runner.parar()
            null -> {}
            else -> runner.responder(intent.getIntExtra("id", -1), r)
        }
    }

    companion object {
        fun pi(c: Context, id: Int, resposta: String): PendingIntent = PendingIntent.getBroadcast(
            c, (id * 10 + resposta.hashCode()) and 0x7fffffff,
            Intent(c, ActionReceiver::class.java).putExtra("id", id).putExtra("resposta", resposta),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
    }
}
