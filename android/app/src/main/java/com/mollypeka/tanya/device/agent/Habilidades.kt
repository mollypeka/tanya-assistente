package com.mollypeka.tanya.device.agent

import com.mollypeka.tanya.device.TanyaApp
import com.mollypeka.tanya.device.access.Tela
import com.mollypeka.tanya.device.access.TanyaAccessibility
import com.mollypeka.tanya.device.data.Habilidade
import com.mollypeka.tanya.device.messages.Mensagens
import com.mollypeka.tanya.device.wallpaper.Papel

/**
 * Habilidades nativas (feitas em código, com verificação própria) + a semeadura do banco.
 * As aprendidas ficam em "aprendidas/..." e são repetidas pelo TaskRunner.repetir().
 */
object Habilidades {

    private val NATIVAS = listOf(
        Habilidade("android/open_application", "Abrir aplicativo", "abrir um aplicativo pelo nome",
            permissoes = "nenhuma", parametros = "app", verificacao = "o app aparece em primeiro plano", nativa = true),
        Habilidade("android/open_settings", "Abrir configurações", "abrir uma tela de configurações do Android",
            parametros = "tela", verificacao = "a tela de configurações abre", nativa = true),
        Habilidade("android/manage_bluetooth", "Bluetooth", "abrir as configurações de Bluetooth para ligar/desligar/parear",
            parametros = "", verificacao = "a tela de Bluetooth abre", nativa = true),
        Habilidade("media/control", "Controlar música", "tocar, pausar, próxima ou anterior na música que está tocando",
            permissoes = "acesso a notificações", parametros = "comando", verificacao = "o estado do player muda", nativa = true),
        Habilidade("wallpaper/change_wallpaper", "Trocar papel de parede",
            "aplicar uma imagem recebida (ou de um link) como papel de parede da tela inicial, de bloqueio ou ambas",
            apps = "android", permissoes = "papel de parede", parametros = "imagem,tela,estilo",
            resultadoEsperado = "papel de parede trocado", verificacao = "o id do papel de parede do Android muda", nativa = true),
        Habilidade("pinterest/search_images", "Buscar imagens no Pinterest",
            "abrir a busca do Pinterest para escolher uma imagem e mandar para a Tanya pelo Compartilhar",
            apps = "com.pinterest", parametros = "busca", verificacao = "a imagem escolhida chega como opção", nativa = true),
        Habilidade("whatsapp/send_message", "Mandar mensagem no WhatsApp",
            "mandar uma mensagem no WhatsApp para um contato, com confirmação e verificação do envio",
            apps = "com.whatsapp", permissoes = "acessibilidade, contatos", parametros = "contato,texto",
            verificacao = "a mensagem aparece na conversa e o campo fica vazio", nativa = true),
        Habilidade("sms/send_message", "Mandar SMS", "mandar um SMS para um contato, com confirmação",
            permissoes = "SMS, contatos", parametros = "contato,texto", verificacao = "o Android confirma o envio", nativa = true),
        Habilidade("android/device_info", "Informações do aparelho", "bateria, armazenamento, rede, modelo",
            parametros = "", verificacao = "dados lidos do sistema", nativa = true),
    )

    suspend fun semear(app: TanyaApp) {
        val dao = app.db.habilidades()
        NATIVAS.forEach { n -> if (dao.pegar(n.caminho) == null) dao.salvar(n) }
    }

    private fun p(params: Map<String, String>, vararg nomes: String): String =
        nomes.firstNotNullOfOrNull { n -> params.entries.firstOrNull { it.key.equals(n, true) }?.value?.takeIf { it.isNotBlank() } } ?: ""

    /** Roda uma habilidade nativa usando o mesmo caminho de confirmação/segurança do agente. */
    suspend fun nativa(r: TaskRunner, h: Habilidade, params: Map<String, String>, objetivo: String): Triple<Boolean, String, List<Acao>> {
        val tela = TanyaAccessibility.atual?.tela() ?: Tela("", emptyList())
        val acao = when (h.caminho) {
            "android/open_application" -> Acao("open_app", alvo = p(params, "app", "nome", "aplicativo"))
            "android/open_settings" -> Acao("open_settings", alvo = p(params, "tela", "config"))
            "android/manage_bluetooth" -> Acao("open_settings", alvo = "bluetooth")
            "media/control" -> Acao("media", alvo = p(params, "comando", "acao").ifBlank { "toggle" })
            "wallpaper/change_wallpaper" -> {
                if (Papel.candidatas(TanyaApp.instance).isEmpty() && !p(params, "imagem", "link").startsWith("http")) {
                    return Triple(false, "Ainda não tenho nenhuma imagem. Abra a imagem (ex.: no Pinterest), toque em " +
                        "Compartilhar > Mandar para a Tanya e peça de novo.", emptyList())
                }
                Acao("set_wallpaper", alvo = p(params, "imagem", "link").ifBlank { "ultima" },
                    extra = p(params, "tela").ifBlank { "ambas" }, texto = p(params, "estilo"))
            }
            "pinterest/search_images" -> Acao("search_pinterest", texto = p(params, "busca", "query", "estilo").ifBlank { objetivo })
            "whatsapp/send_message" -> Acao("send_whatsapp", alvo = p(params, "contato", "destinatario", "para"),
                texto = p(params, "texto", "mensagem"))
            "sms/send_message" -> Acao("send_sms", alvo = p(params, "contato", "destinatario", "para"),
                texto = p(params, "texto", "mensagem"))
            "android/device_info" -> Acao("device_info")
            else -> return Triple(false, "habilidade nativa desconhecida: ${h.caminho}", emptyList())
        }
        if (acao.tipo in setOf("send_whatsapp", "send_sms")) {
            if (acao.alvo.isBlank() || acao.texto.isBlank()) return Triple(false, "Faltou o contato ou o texto da mensagem.", emptyList())
            if (Mensagens.acharContato(TanyaApp.instance, acao.alvo) == null) {
                return Triple(false, "Não achei \"${acao.alvo}\" nos contatos (dê a permissão de Contatos ou diga o número).", emptyList())
            }
        }
        val res = r.agir(acao, tela) ?: return Triple(false, "Você não autorizou.", emptyList())
        return Triple(res.first, res.second, if (res.first) listOf(acao) else emptyList())
    }
}
