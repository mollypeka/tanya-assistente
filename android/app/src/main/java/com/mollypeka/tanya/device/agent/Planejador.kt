package com.mollypeka.tanya.device.agent

import com.mollypeka.tanya.device.access.Tela
import com.mollypeka.tanya.device.data.Habilidade
import org.json.JSONObject

/** Plano de uma tarefa: etapas, habilidade escolhida (se houver), parâmetros e permissões. */
data class Plano(
    val etapas: List<String>,
    val habilidade: String?,
    val parametros: Map<String, String>,
    val permissoes: List<String>,
)

object Planejador {

    val REGRAS = """
Você é a Tanya, agente que opera um celular Android (Samsung) pelo serviço de acessibilidade, a pedido do dono.
Regras que você NUNCA quebra:
- Nunca contorne login, senha, PIN, captcha, verificação, pagamento ou proteção de apps. Se aparecer, peça para ele fazer (ask_user) ou falhe.
- Nunca digite senhas. Nunca toque em telas de permissão do Android: quem concede permissão é ele.
- Enviar mensagem, pagar, comprar, apagar, publicar, compartilhar dados pessoais, mudar segurança: marque "sensivel": true.
- Prefira alvos pelo texto, descrição ou id do elemento (como aparecem na tela); coordenadas (tap_xy) só em último caso.
- Não faça toques aleatórios. Se não souber, pergunte (ask_user) ou falhe explicando.
- Não repita uma ação que já falhou do mesmo jeito; tente outro caminho permitido.
""".trimIndent()

    private val ACOES = """
Ações possíveis (campo "tipo"):
open_app(alvo=nome do app) | open_url(alvo=link) | open_settings(alvo=wifi|bluetooth|tela|som|bateria|apps|papel de parede|...)
ui_click(alvo=texto, descrição, id ou [índice] do elemento) | ui_type(alvo=campo, texto=o que escrever)
ui_scroll(alvo=opcional, extra=baixo|cima) | back | home | recents | notifications | wait(alvo=ms)
tap_xy(alvo="x,y" em fração da tela, ex. "0.5,0.8") | media(alvo=play|pause|toggle|next|previous)
set_wallpaper(alvo=ultima|candidata:N|link, extra=inicio|bloqueio|ambas, texto=estilo)
send_whatsapp(alvo=contato ou número, texto=mensagem) | send_sms(alvo=contato ou número, texto=mensagem)
search_pinterest(texto=o que buscar) | device_info | ask_user(texto=pergunta)
done(texto=o que foi feito e como você conferiu) | fail(texto=por que não deu)
""".trimIndent()

    suspend fun planejar(g: Gemini, objetivo: String, habilidades: List<Habilidade>, candidatas: Int): Plano {
        val lista = habilidades.joinToString("\n") {
            "- ${it.caminho}: ${it.objetivo}" + (if (it.parametros.isNotBlank()) " [parâmetros: ${it.parametros}]" else "") +
                (if (it.precisaRevalidar) " (precisa revalidar)" else "")
        }
        val pedido = """
Pedido do dono: "$objetivo"
Imagens recebidas para papel de parede: $candidatas
Habilidades que você já sabe:
$lista

Responda SÓ com JSON:
{"etapas": ["etapa curta", ...], "habilidade": "caminho de uma habilidade acima que resolve o pedido inteiro, ou null",
 "parametros": {"nome": "valor"}, "permissoes": ["acessibilidade", "contatos", ...]}
Use uma habilidade só se ela servir de verdade. Preencha os parâmetros dela a partir do pedido.
""".trimIndent()
        val resp = g.perguntar(REGRAS, pedido)
        val o = Texto.extrairJson(resp) ?: JSONObject()
        val etapas = o.optJSONArray("etapas")?.let { a -> (0 until a.length()).map { a.optString(it) } } ?: listOf(objetivo)
        val hab = o.optString("habilidade", "").takeIf { it.isNotBlank() && it != "null" }
        val params = mutableMapOf<String, String>()
        o.optJSONObject("parametros")?.let { p -> p.keys().forEach { k -> params[k] = p.optString(k) } }
        val perms = o.optJSONArray("permissoes")?.let { a -> (0 until a.length()).map { a.optString(it) } } ?: emptyList()
        return Plano(etapas, hab, params, perms)
    }

    fun pedidoPasso(objetivo: String, plano: List<String>, historico: List<String>, tela: Tela, candidatas: Int, comImagem: Boolean) = """
Objetivo: "$objetivo"
Plano: ${plano.joinToString(" > ")}
Imagens recebidas para papel de parede: $candidatas
O que já foi feito (ação -> resultado):
${historico.takeLast(10).joinToString("\n").ifBlank { "(nada ainda)" }}

Tela atual:
${tela.resumo()}
${if (comImagem) "(A imagem anexada é um print da tela atual: use para entender o que os elementos não dizem.)" else ""}

$ACOES

Escolha a PRÓXIMA ação (uma só). Confira pela tela se o passo anterior funcionou.
Quando o objetivo estiver feito e conferido na tela, use done.
Responda SÓ com JSON: {"tipo": "...", "alvo": "...", "texto": "...", "extra": "...", "motivo": "por quê", "sensivel": false}
""".trimIndent()

    suspend fun proximaAcao(g: Gemini, pedido: String, imagem: ByteArray?): Acao? {
        val resp = g.perguntar(REGRAS, pedido, imagem)
        val o = Texto.extrairJson(resp) ?: return null
        val a = Acao.de(o.optJSONObject("acao") ?: o)
        return a.takeIf { it.tipo in Acao.TIPOS }
    }
}
