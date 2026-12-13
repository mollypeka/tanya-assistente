package com.mollypeka.tanya.device.agent

import android.util.Base64
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/**
 * Cérebro do app: tenta o Gemini e, se ele bater o limite grátis (ou falhar), passa para o Groq e o OpenRouter.
 * As chaves ficam só no aparelho.
 */
class Gemini(
    private val chave: () -> String,
    private val modelo: () -> String,
    private val reservas: () -> List<Reserva> = { emptyList() },
) {

    /** IA reserva compatível com OpenAI: nome, endereço, chave e modelos (o primeiro que enxerga imagem vem antes). */
    data class Reserva(val nome: String, val base: String, val chave: String, val modelosImagem: List<String>,
                       val modelosTexto: List<String>)

    class SemChave : Exception("Coloque a chave do Gemini ou do Groq em Ajustes.")

    companion object {
        @Volatile private var geminiDescansaAte = 0L
        @Volatile var ultimoCerebro = ""

        fun reservasPadrao(groq: String, openrouter: String): List<Reserva> = buildList {
            if (groq.isNotBlank()) add(Reserva("Groq", "https://api.groq.com/openai/v1", groq,
                listOf("meta-llama/llama-4-scout-17b-16e-instruct", "meta-llama/llama-4-maverick-17b-128e-instruct"),
                listOf("meta-llama/llama-4-scout-17b-16e-instruct", "llama-3.3-70b-versatile", "openai/gpt-oss-120b")))
            if (openrouter.isNotBlank()) add(Reserva("OpenRouter", "https://openrouter.ai/api/v1", openrouter,
                listOf("openrouter/free", "google/gemma-3-27b-it:free"),
                listOf("openrouter/free", "deepseek/deepseek-chat-v3-0324:free")))
        }
    }

    suspend fun perguntar(sistema: String, texto: String, imagemPng: ByteArray? = null, temperatura: Double = 0.2): String =
        withContext(Dispatchers.IO) {
            val k = chave()
            val res = reservas()
            if (k.isBlank() && res.isEmpty()) throw SemChave()
            var erroGemini = "sem chave"
            if (k.isNotBlank() && System.currentTimeMillis() >= geminiDescansaAte) {
                try {
                    return@withContext perguntarGemini(k, sistema, texto, imagemPng, temperatura)
                        .also { ultimoCerebro = "Gemini" }
                } catch (e: IllegalStateException) {
                    erroGemini = e.message ?: "falhou"
                    if (erroGemini.contains("429")) geminiDescansaAte = System.currentTimeMillis() + 30 * 60_000L
                }
            }
            var erros = "Gemini: $erroGemini"
            for (r in res) {
                try {
                    return@withContext perguntarCompat(r, sistema, texto, imagemPng, temperatura)
                        .also { ultimoCerebro = r.nome }
                } catch (e: Exception) {
                    erros += "; ${r.nome}: ${e.message}"
                }
            }
            throw IllegalStateException(
                if (res.isEmpty()) "O Gemini não respondeu ($erroGemini). Coloque a chave do Groq em Ajustes como reserva."
                else "Nenhuma IA respondeu ($erros)")
        }

    /** Foto da tela menor e em JPEG: as reservas aceitam imagens pequenas. */
    private fun jpegPequeno(png: ByteArray): ByteArray {
        val bmp = android.graphics.BitmapFactory.decodeByteArray(png, 0, png.size) ?: return png
        val largura = 720
        val b = if (bmp.width > largura)
            android.graphics.Bitmap.createScaledBitmap(bmp, largura, bmp.height * largura / bmp.width, true) else bmp
        val out = java.io.ByteArrayOutputStream()
        b.compress(android.graphics.Bitmap.CompressFormat.JPEG, 70, out)
        return out.toByteArray()
    }

    private fun perguntarCompat(r: Reserva, sistema: String, texto: String, imagemPng: ByteArray?, temperatura: Double): String {
        val conteudo: Any = if (imagemPng != null) JSONArray()
            .put(JSONObject().put("type", "text").put("text", texto))
            .put(JSONObject().put("type", "image_url").put("image_url", JSONObject()
                .put("url", "data:image/jpeg;base64," + Base64.encodeToString(jpegPequeno(imagemPng), Base64.NO_WRAP))))
        else texto
        var ultimo = ""
        for (m in if (imagemPng != null) r.modelosImagem else r.modelosTexto) {
            val corpo = JSONObject().put("model", m).put("temperature", temperatura).put("max_tokens", 1500)
                .put("messages", JSONArray()
                    .put(JSONObject().put("role", "system").put("content", sistema))
                    .put(JSONObject().put("role", "user").put("content", conteudo)))
            val con = URL("${r.base}/chat/completions").openConnection() as HttpURLConnection
            try {
                con.requestMethod = "POST"
                con.connectTimeout = 20_000
                con.readTimeout = 90_000
                con.doOutput = true
                con.setRequestProperty("Content-Type", "application/json")
                con.setRequestProperty("Authorization", "Bearer ${r.chave}")
                con.outputStream.use { it.write(corpo.toString().toByteArray()) }
                val codigo = con.responseCode
                val resp = (if (codigo in 200..299) con.inputStream else con.errorStream)?.bufferedReader()?.readText() ?: ""
                if (codigo in 200..299) {
                    val txt = JSONObject(resp).optJSONArray("choices")?.optJSONObject(0)
                        ?.optJSONObject("message")?.optString("content").orEmpty()
                    if (txt.isNotBlank()) return txt
                    ultimo = "resposta vazia"
                } else {
                    ultimo = "erro $codigo: ${resp.take(150)}"
                    if (codigo == 401) break
                }
            } finally {
                con.disconnect()
            }
        }
        throw IllegalStateException(ultimo)
    }

    private fun perguntarGemini(k: String, sistema: String, texto: String, imagemPng: ByteArray?, temperatura: Double): String {
            run {
            val partes = JSONArray()
            if (imagemPng != null) {
                partes.put(JSONObject().put("inline_data", JSONObject()
                    .put("mime_type", "image/png")
                    .put("data", Base64.encodeToString(imagemPng, Base64.NO_WRAP))))
            }
            partes.put(JSONObject().put("text", texto))
            val corpo = JSONObject()
                .put("systemInstruction", JSONObject().put("parts", JSONArray().put(JSONObject().put("text", sistema))))
                .put("contents", JSONArray().put(JSONObject().put("role", "user").put("parts", partes)))
                .put("generationConfig", JSONObject().put("temperature", temperatura))
            var ultimoErro = ""
            for (m in listOf(modelo(), "gemini-3.5-flash-lite").distinct()) {
                val con = URL("https://generativelanguage.googleapis.com/v1beta/models/$m:generateContent")
                    .openConnection() as HttpURLConnection
                try {
                    con.requestMethod = "POST"
                    con.connectTimeout = 20_000
                    con.readTimeout = 90_000
                    con.doOutput = true
                    con.setRequestProperty("Content-Type", "application/json")
                    con.setRequestProperty("x-goog-api-key", k)
                    con.outputStream.use { it.write(corpo.toString().toByteArray()) }
                    val codigo = con.responseCode
                    val resp = (if (codigo in 200..299) con.inputStream else con.errorStream)
                        ?.bufferedReader()?.readText() ?: ""
                    if (codigo in 200..299) {
                        val cand = JSONObject(resp).optJSONArray("candidates")?.optJSONObject(0)
                        val ps = cand?.optJSONObject("content")?.optJSONArray("parts") ?: JSONArray()
                        val sb = StringBuilder()
                        for (i in 0 until ps.length()) sb.append(ps.getJSONObject(i).optString("text"))
                        if (sb.isNotBlank()) return sb.toString()
                        ultimoErro = "resposta vazia"
                    } else {
                        ultimoErro = "erro $codigo: ${resp.take(200)}"
                        if (codigo in listOf(400, 401, 403)) break
                    }
                } finally {
                    con.disconnect()
                }
            }
            throw IllegalStateException("O Gemini não respondeu ($ultimoErro)")
            }
    }
}
