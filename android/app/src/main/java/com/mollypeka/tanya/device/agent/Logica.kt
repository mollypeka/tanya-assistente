package com.mollypeka.tanya.device.agent

import org.json.JSONArray
import org.json.JSONObject
import java.text.Normalizer

/**
 * Uma ação que a Tanya pode fazer. Alvos são SEMÂNTICOS (texto, descrição, id da view),
 * nunca coordenadas fixas, para a habilidade continuar valendo se a tela mudar um pouco.
 */
data class Acao(
    val tipo: String,
    val alvo: String = "",          // texto / descrição / id do elemento, ou nome do app, url, tela...
    val texto: String = "",         // o que digitar, mensagem, consulta...
    val extra: String = "",         // contato, tela do papel de parede (inicio|bloqueio|ambas), direção...
    val motivo: String = "",        // por que a IA escolheu esta ação (aparece no painel)
    val sensivelIA: Boolean = false,
) {
    fun json(): JSONObject = JSONObject()
        .put("tipo", tipo).put("alvo", alvo).put("texto", texto).put("extra", extra).put("motivo", motivo)

    fun resumo(): String = buildString {
        append(tipo)
        if (alvo.isNotBlank()) append(" \"").append(alvo).append('"')
        if (texto.isNotBlank()) append(" texto=\"").append(texto.take(60)).append('"')
        if (extra.isNotBlank()) append(" (").append(extra).append(')')
    }

    companion object {
        val TIPOS = setOf(
            "open_app", "open_url", "open_settings", "ui_click", "ui_type", "ui_scroll", "back", "home",
            "recents", "notifications", "wait", "tap_xy", "set_wallpaper", "send_whatsapp", "send_sms",
            "media", "search_pinterest", "device_info", "ask_user", "done", "fail",
        )

        fun de(o: JSONObject): Acao = Acao(
            tipo = o.optString("tipo", o.optString("action", "")).trim(),
            alvo = o.optString("alvo", o.optString("target", "")),
            texto = o.optString("texto", o.optString("text", "")),
            extra = o.optString("extra", ""),
            motivo = o.optString("motivo", o.optString("reason", "")),
            sensivelIA = o.optBoolean("sensivel", o.optBoolean("sensitive", false)),
        )

        fun lista(json: String): List<Acao> = try {
            val arr = JSONArray(json)
            (0 until arr.length()).map { de(arr.getJSONObject(it)) }
        } catch (e: Exception) {
            emptyList()
        }

        fun listaJson(acoes: List<Acao>): String = JSONArray().apply { acoes.forEach { put(it.json()) } }.toString()
    }
}

object Texto {
    fun semAcento(s: String): String =
        Normalizer.normalize(s.lowercase(), Normalizer.Form.NFD).replace(Regex("\\p{M}+"), "")

    fun palavras(s: String): Set<String> =
        semAcento(s).split(Regex("[^a-z0-9]+")).filter { it.length >= 3 }.toSet() - VAZIAS

    private val VAZIAS = setOf("para", "pra", "com", "uma", "que", "por", "the", "meu", "minha", "tanya", "favor",
        "voce", "quero", "faz", "fazer")

    /** Pega o primeiro objeto JSON {...} de uma resposta da IA (que às vezes vem com texto em volta). */
    fun extrairJson(resposta: String): JSONObject? {
        val limpo = resposta.replace("```json", "").replace("```", "")
        var inicio = limpo.indexOf('{')
        while (inicio >= 0) {
            var nivel = 0
            var dentroString = false
            var escape = false
            for (i in inicio until limpo.length) {
                val c = limpo[i]
                if (dentroString) {
                    if (escape) escape = false
                    else if (c == '\\') escape = true
                    else if (c == '"') dentroString = false
                    continue
                }
                when (c) {
                    '"' -> dentroString = true
                    '{' -> nivel++
                    '}' -> {
                        nivel--
                        if (nivel == 0) {
                            return try {
                                JSONObject(limpo.substring(inicio, i + 1))
                            } catch (e: Exception) {
                                null
                            }
                        }
                    }
                }
            }
            inicio = limpo.indexOf('{', inicio + 1)
        }
        return null
    }

    /** Parecido de 0 a 1 entre dois pedidos (para achar uma habilidade já conhecida). */
    fun parecido(a: String, b: String): Double {
        val pa = palavras(a)
        val pb = palavras(b)
        if (pa.isEmpty() || pb.isEmpty()) return 0.0
        val iguais = pa.count { x -> pb.any { y -> x == y || (x.length > 4 && y.length > 4 && (x.startsWith(y.take(5)) || y.startsWith(x.take(5)))) } }
        return iguais.toDouble() / (pa.size + pb.size - iguais)
    }
}

/**
 * Segurança: o que SEMPRE pede confirmação, e o que ela NUNCA faz sozinha.
 * Vale em qualquer nível de autonomia.
 */
object Seguranca {
    private val PALAVRAS_SENSIVEIS = listOf(
        "enviar", "send", "mandar", "pagar", "pagamento", "pay", "comprar", "compra", "buy", "checkout",
        "finalizar pedido", "excluir", "apagar", "delete", "remover", "desinstalar", "uninstall", "publicar",
        "postar", "post", "compartilhar", "share", "permitir", "allow", "conceder", "pix", "transferir",
        "transferencia", "confirmar compra", "assinar", "subscribe", "formatar", "redefinir", "reset",
    )
    private val PACOTES_SENSIVEIS = listOf(
        "nu.production", "itau", "bradesco", "santander", "bb.android", "caixa", "intermedium", "picpay", "mercadopago",
        "paypal", "c6bank", "nubank", "binance", "mercadolibre", "shopee", "amazon", "aliexpress",
    )
    private val PACOTES_PROIBIDOS = listOf("permissioncontroller", "packageinstaller")

    val TIPOS_SEMPRE_CONFIRMAR = setOf("send_whatsapp", "send_sms", "set_wallpaper")

    /** Motivo para pedir confirmação, ou null se a ação é tranquila. */
    fun motivoConfirmacao(acao: Acao, pacoteAtual: String): String? {
        if (acao.tipo in TIPOS_SEMPRE_CONFIRMAR) return when (acao.tipo) {
            "send_whatsapp", "send_sms" -> "enviar mensagem"
            else -> "mudar o papel de parede"
        }
        if (acao.sensivelIA) return "a própria Tanya marcou como importante: ${acao.motivo.take(80)}"
        val pac = pacoteAtual.lowercase()
        if (acao.tipo in setOf("ui_click", "ui_type", "tap_xy") && PACOTES_SENSIVEIS.any { pac.contains(it) }) {
            return "app de banco ou compras ($pacoteAtual)"
        }
        if (acao.tipo in setOf("ui_click", "tap_xy")) {
            val alvo = Texto.semAcento(acao.alvo)
            PALAVRAS_SENSIVEIS.firstOrNull { p -> Regex("\\b" + Regex.escape(Texto.semAcento(p)) + "\\b").containsMatchIn(alvo) }
                ?.let { return "botão \"${acao.alvo}\" ($it)" }
        }
        if (acao.tipo == "open_settings" && Texto.semAcento(acao.alvo).let { it.contains("seguranca") || it.contains("security") }) {
            return "configurações de segurança"
        }
        return null
    }

    /** Motivo para RECUSAR (nem com confirmação ela faz sozinha), ou null. */
    fun motivoRecusa(acao: Acao, pacoteAtual: String, temCampoSenha: Boolean): String? {
        val pac = pacoteAtual.lowercase()
        if (PACOTES_PROIBIDOS.any { pac.contains(it) } && acao.tipo in setOf("ui_click", "tap_xy", "ui_type")) {
            return "telas de permissão do Android: quem concede permissão é você, com o seu dedo"
        }
        if (temCampoSenha && acao.tipo == "ui_type") {
            return "campo de senha/PIN: a Tanya nunca digita senhas"
        }
        return null
    }
}

/** Impede ficar repetindo uma ação que não está dando resultado. */
class GuardaRepeticao(private val maxIguais: Int = 3, private val maxSemMudanca: Int = 4) {
    private val ultimas = ArrayDeque<String>()
    private var semMudanca = 0

    /** Devolve um motivo para parar, ou null para continuar. */
    fun registrar(acao: Acao, telaMudou: Boolean): String? {
        val chave = acao.resumo()
        ultimas.addLast(chave)
        if (ultimas.size > maxIguais) ultimas.removeFirst()
        semMudanca = if (telaMudou || acao.tipo in setOf("wait", "ask_user", "device_info")) 0 else semMudanca + 1
        if (ultimas.size == maxIguais && ultimas.all { it == chave }) return "repeti \"$chave\" $maxIguais vezes sem sucesso"
        if (semMudanca >= maxSemMudanca) return "fiz $maxSemMudanca ações seguidas e a tela não mudou"
        return null
    }
}
