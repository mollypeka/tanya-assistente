package com.mollypeka.tanya.device.chat

import android.content.Context
import android.media.AudioAttributes
import android.media.MediaPlayer
import com.mollypeka.tanya.device.TanyaApp
import com.mollypeka.tanya.device.agent.Gemini
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.net.ConnectException
import java.net.HttpURLConnection
import java.net.URL

/** Uma linha do chat. tipo: voce | tanya | status */
data class Msg(val id: Long, val tipo: String, val texto: String, val hora: Long)

/**
 * O chat da Tanya.
 * - Com a Tanya do Termux ligada: tudo passa por ela (mesma memória, ações, voz Fish no Termux).
 *   O app manda o texto (POST /enviar) e recebe tudo o que acontece (GET /eventos), inclusive o que você
 *   falou no microfone.
 * - Com a Tanya do Termux desligada: o app responde sozinho (Gemini > Groq > OpenRouter) e fala com a
 *   voz Fish, se a chave estiver em Ajustes.
 */
object Chat {
    private const val URL_BASE = "http://127.0.0.1:8835"
    private val escopo = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val _msgs = MutableStateFlow<List<Msg>>(emptyList())
    val msgs: StateFlow<List<Msg>> = _msgs
    /** null = verificando, true = Tanya do Termux, false = só o app */
    private val _online = MutableStateFlow<Boolean?>(null)
    val online: StateFlow<Boolean?> = _online
    /** Por que não conectou (aparece embaixo do nome) */
    private val _motivo = MutableStateFlow("")
    val motivo: StateFlow<String> = _motivo
    private val _pensando = MutableStateFlow(false)
    val pensando: StateFlow<Boolean> = _pensando
    private var laco: Job? = null
    private var desde = 0L
    private var proxLocal = -1L
    private val pendentes = mutableListOf<String>()
    private var carregado = false
    private var player: MediaPlayer? = null

    private val prefs get() = TanyaApp.instance.prefs

    // ---------------- guardar o histórico no aparelho ----------------
    private fun arq(c: Context) = File(c.filesDir, "chat.json")

    fun carregar(c: Context) {
        if (carregado) return
        carregado = true
        try {
            val a = JSONArray(arq(c).readText())
            _msgs.value = (0 until a.length()).map {
                val o = a.getJSONObject(it)
                Msg(o.getLong("id"), o.getString("tipo"), o.getString("texto"), o.getLong("hora"))
            }
        } catch (_: Exception) {}
    }

    private fun salvar() {
        val c = TanyaApp.instance
        val a = JSONArray()
        _msgs.value.takeLast(300).forEach {
            a.put(JSONObject().put("id", it.id).put("tipo", it.tipo).put("texto", it.texto).put("hora", it.hora))
        }
        try { arq(c).writeText(a.toString()) } catch (_: Exception) {}
    }

    private fun adicionar(m: Msg) {
        _msgs.value = (_msgs.value + m).takeLast(300)
        salvar()
    }

    fun limpar() {
        _msgs.value = emptyList()
        salvar()
    }

    private fun ultimaHora() = _msgs.value.lastOrNull { it.id > 0 }?.hora ?: 0L

    // ---------------- conversa com a Tanya do Termux ----------------
    private fun http(caminho: String, corpo: JSONObject? = null, leitura: Int = 10_000): JSONObject {
        val con = URL(URL_BASE + caminho).openConnection() as HttpURLConnection
        try {
            con.connectTimeout = 2500
            con.readTimeout = leitura
            con.setRequestProperty("X-Tanya-Token", prefs.tokenPonte)
            if (corpo != null) {
                con.requestMethod = "POST"
                con.doOutput = true
                con.setRequestProperty("Content-Type", "application/json")
                con.outputStream.use { it.write(corpo.toString().toByteArray()) }
            }
            val codigo = con.responseCode
            val txt = (if (codigo in 200..299) con.inputStream else con.errorStream)?.bufferedReader()?.readText() ?: "{}"
            if (codigo == 401) throw IllegalStateException("token")
            return JSONObject(txt)
        } finally {
            con.disconnect()
        }
    }

    /** Liga o laço que busca as mensagens (enquanto o app estiver aberto). */
    fun ligar() {
        if (laco?.isActive == true) return
        laco = escopo.launch {
            var primeiro = true
            while (isActive) {
                try {
                    val r = http("/eventos?desde=$desde&espera=${if (primeiro) 0 else 25}", leitura = 35_000)
                    _online.value = true
                    _motivo.value = ""
                    val ultimo = r.optLong("ultimo", 0)
                    if (ultimo < desde) desde = 0 // a Tanya reiniciou
                    val evs = r.optJSONArray("eventos") ?: JSONArray()
                    val base = ultimaHora()
                    for (i in 0 until evs.length()) {
                        val e = evs.getJSONObject(i)
                        val id = e.getLong("id")
                        desde = maxOf(desde, id)
                        val hora = e.getLong("hora")
                        val tipo = e.getString("tipo")
                        val texto = e.getString("texto")
                        if (hora <= base) continue // já está no histórico
                        if (tipo == "voce" && pendentes.remove(texto)) continue // eu mesmo mandei
                        if (tipo == "tanya") _pensando.value = false
                        adicionar(Msg(id, tipo, texto, hora))
                    }
                    primeiro = false
                } catch (e: IllegalStateException) {
                    _online.value = false
                    _motivo.value = "o token do Termux é diferente: Ajustes > Copiar comando, cole no Termux e religue a Tanya"
                    delay(8000)
                } catch (e: Exception) {
                    _online.value = false
                    _motivo.value = if (e is ConnectException) "a Tanya não está ligada no Termux (digite tanya)"
                        else "erro: ${e.javaClass.simpleName} ${e.message?.take(80) ?: ""}"
                    primeiro = true
                    delay(if (e is ConnectException) 4000 else 2000)
                }
            }
        }
    }

    fun desligar() {
        laco?.cancel()
        laco = null
    }

    fun enviar(texto: String) {
        val t = texto.trim()
        if (t.isEmpty()) return
        adicionar(Msg(proxLocal--, "voce", t, System.currentTimeMillis()))
        _pensando.value = true
        escopo.launch {
            val foiTermux = try {
                synchronized(pendentes) { pendentes.add(t) }
                http("/enviar", JSONObject().put("texto", t).put("voz", prefs.chatVoz))
                true
            } catch (e: Exception) {
                synchronized(pendentes) { pendentes.remove(t) }
                false
            }
            if (!foiTermux) {
                _online.value = false
                responderSozinho(t)
            }
        }
    }

    // ---------------- sem a Tanya do Termux: o app responde ----------------
    private val gemini = Gemini({ prefs.geminiKey }, { prefs.modelo },
        { Gemini.reservasPadrao(prefs.groqKey, prefs.openrouterKey) })

    private suspend fun responderSozinho(texto: String) {
        val conversa = _msgs.value.filter { it.tipo != "status" }.takeLast(14)
            .joinToString("\n") { (if (it.tipo == "voce") "Comandante: " else "Tanya: ") + it.texto }
        val sistema = """Você é a Tanya Degurechaff, assistente pessoal do Fabio (o Comandante): uma garota de 16 anos,
inteligente, cínica e sarcástica, mas que no fundo cuida dele. Fale em português do Brasil, curto e natural
(1 a 4 frases), sem markdown a menos que ele peça um texto. Agora você está respondendo pelo app do celular,
sem o seu cérebro completo do Termux (memória e ações ficam lá); se ele pedir algo que precisa disso, diga
para ligar a Tanya no Termux."""
        val resposta = try {
            gemini.perguntar(sistema, "$conversa\nTanya:", temperatura = 0.8).trim().removePrefix("Tanya:").trim()
        } catch (e: Gemini.SemChave) {
            "Sem a Tanya do Termux ligada eu preciso de uma chave do Gemini ou do Groq em Ajustes."
        } catch (e: Exception) {
            "Não consegui responder agora (${e.message?.take(120)})."
        }
        _pensando.value = false
        adicionar(Msg(proxLocal--, "tanya", resposta, System.currentTimeMillis()))
        if (prefs.chatVoz) falarFish(resposta)
    }

    /** Voz da Tanya (Fish Audio) tocada pelo app. */
    private suspend fun falarFish(texto: String) = withContext(Dispatchers.IO) {
        val chave = prefs.fishKey
        val voz = prefs.fishVoz
        if (chave.isBlank() || voz.isBlank()) return@withContext
        try {
            val con = URL("https://api.fish.audio/v1/tts").openConnection() as HttpURLConnection
            con.requestMethod = "POST"
            con.connectTimeout = 15_000
            con.readTimeout = 60_000
            con.doOutput = true
            con.setRequestProperty("Authorization", "Bearer $chave")
            con.setRequestProperty("Content-Type", "application/json")
            con.setRequestProperty("model", prefs.fishModelo)
            val corpo = JSONObject().put("text", texto.take(1500)).put("reference_id", voz).put("format", "mp3")
                .put("latency", "balanced")
            con.outputStream.use { it.write(corpo.toString().toByteArray()) }
            if (con.responseCode !in 200..299) {
                val erro = con.errorStream?.bufferedReader()?.readText()?.take(120)
                adicionar(Msg(proxLocal--, "status", "voz Fish: erro ${con.responseCode} $erro", System.currentTimeMillis()))
                return@withContext
            }
            val arq = File(TanyaApp.instance.cacheDir, "fala.mp3")
            con.inputStream.use { ent -> arq.outputStream().use { ent.copyTo(it) } }
            withContext(Dispatchers.Main) {
                player?.release()
                player = MediaPlayer().apply {
                    setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANT)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
                    setDataSource(arq.absolutePath)
                    setOnCompletionListener { it.release(); if (player === it) player = null }
                    prepare()
                    start()
                }
            }
        } catch (e: Exception) {
            adicionar(Msg(proxLocal--, "status", "voz Fish falhou: ${e.message?.take(100)}", System.currentTimeMillis()))
        }
    }

    fun calar() {
        player?.let { try { it.stop() } catch (_: Exception) {}; it.release() }
        player = null
    }
}
