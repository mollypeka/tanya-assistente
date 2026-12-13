package com.mollypeka.tanya.device.agent

import android.util.Base64
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/** Cliente mínimo do Gemini (REST). A chave fica só no aparelho. */
class Gemini(private val chave: () -> String, private val modelo: () -> String) {

    class SemChave : Exception("Coloque a chave do Gemini em Ajustes (a mesma da Tanya).")

    suspend fun perguntar(sistema: String, texto: String, imagemPng: ByteArray? = null, temperatura: Double = 0.2): String =
        withContext(Dispatchers.IO) {
            val k = chave()
            if (k.isBlank()) throw SemChave()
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
                        if (sb.isNotBlank()) return@withContext sb.toString()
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
