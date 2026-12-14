package com.mollypeka.tanya.device.agent

import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.core.app.NotificationCompat
import com.mollypeka.tanya.device.TanyaApp
import com.mollypeka.tanya.device.access.TanyaAccessibility
import com.mollypeka.tanya.device.access.Tela
import com.mollypeka.tanya.device.bridge.ActionReceiver
import com.mollypeka.tanya.device.capture.Print
import com.mollypeka.tanya.device.data.Habilidade
import com.mollypeka.tanya.device.data.RegistroTarefa
import com.mollypeka.tanya.device.device.Aparelho
import com.mollypeka.tanya.device.messages.Mensagens
import com.mollypeka.tanya.device.notif.TanyaNotificationListener
import com.mollypeka.tanya.device.ui.MainActivity
import com.mollypeka.tanya.device.wallpaper.Papel
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.concurrent.atomic.AtomicInteger

/** Algo que a Tanya está esperando de você: um "sim/não" ou uma resposta. */
data class Pendente(
    val id: Int,
    val tipo: String,                 // confirmar | pergunta
    val pergunta: String,
    val detalhes: String = "",
    val resposta: CompletableDeferred<String?> = CompletableDeferred(),
)

data class EstadoTarefa(
    val ativa: Boolean = false,
    val objetivo: String = "",
    val app: String = "",
    val etapa: String = "",
    val plano: List<String> = emptyList(),
    val permissoes: List<String> = emptyList(),
    val acoes: List<String> = emptyList(),
    val resultado: String = "",
    val erro: String = "",
    val sucesso: Boolean = false,
    val habilidade: String = "",
    val pendente: Pendente? = null,
    val candidatas: Int = 0,
) {
    fun json(): JSONObject = JSONObject()
        .put("ativa", ativa).put("objetivo", objetivo).put("app", app).put("etapa", etapa)
        .put("plano", JSONArray(plano)).put("permissoes", JSONArray(permissoes))
        .put("acoes", JSONArray(acoes.takeLast(30))).put("resultado", resultado).put("erro", erro)
        .put("sucesso", sucesso).put("habilidade", habilidade).put("candidatas", candidatas)
        .put("pendente", pendente?.let { JSONObject().put("id", it.id).put("tipo", it.tipo)
            .put("pergunta", it.pergunta).put("detalhes", it.detalhes) } ?: JSONObject.NULL)
}

/**
 * O cérebro das tarefas no aparelho: entende o pedido, planeja, usa habilidades conhecidas,
 * age na tela, confere cada passo, pede confirmação no que é importante e aprende o procedimento.
 */
class TaskRunner(private val app: TanyaApp) {
    private val escopo = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    private val _estado = MutableStateFlow(EstadoTarefa(candidatas = Papel.candidatas(app).size))
    val estado: StateFlow<EstadoTarefa> = _estado
    private var job: Job? = null
    private val ids = AtomicInteger(1)
    private val gemini = Gemini({ app.prefs.geminiKey }, { app.prefs.modelo },
        { Gemini.reservasPadrao(app.prefs.groqKey, app.prefs.openrouterKey) })

    init {
        escopo.launch { Habilidades.semear(app) }
    }

    private fun atualizar(f: (EstadoTarefa) -> EstadoTarefa) {
        _estado.value = f(_estado.value)
    }

    private fun log(msg: String) = atualizar { it.copy(acoes = (it.acoes + msg).takeLast(60)) }

    fun novaCandidata(arq: File) {
        atualizar { it.copy(candidatas = Papel.candidatas(app).size) }
        log("Imagem recebida para papel de parede: ${arq.name}")
    }

    // ---------------- iniciar / parar ----------------
    fun iniciar(objetivo: String, aprender: Boolean = false, rotina: Boolean = false): Boolean {
        if (job?.isActive == true) return false
        _estado.value = EstadoTarefa(ativa = true, objetivo = objetivo, etapa = "entendendo o pedido",
            candidatas = Papel.candidatas(app).size)
        job = escopo.launch {
            val reg = RegistroTarefa(objetivo = objetivo, inicio = System.currentTimeMillis())
            val id = app.db.tarefas().inserir(reg)
            val (ok, msg, feitas) = try {
                executar(objetivo, aprender, rotina)
            } catch (e: kotlinx.coroutines.CancellationException) {
                Triple(false, "Tarefa interrompida por você.", emptyList<Acao>())
            } catch (e: Gemini.SemChave) {
                Triple(false, e.message ?: "sem chave", emptyList<Acao>())
            } catch (e: Exception) {
                Triple(false, "Erro: ${e.message}", emptyList<Acao>())
            }
            app.db.tarefas().atualizar(reg.copy(id = id, fim = System.currentTimeMillis(), resultado = msg, sucesso = ok,
                acoesJson = Acao.listaJson(feitas)))
            atualizar { it.copy(ativa = false, etapa = if (ok) "concluída" else "parou", resultado = if (ok) msg else it.resultado,
                erro = if (ok) "" else msg, sucesso = ok, pendente = null) }
        }
        return true
    }

    fun parar() {
        _estado.value.pendente?.resposta?.complete(null)
        job?.cancel()
        atualizar { it.copy(ativa = false, etapa = "interrompida", erro = "Tarefa interrompida por você.", pendente = null) }
    }

    fun responder(id: Int, resposta: String?): Boolean {
        val p = _estado.value.pendente ?: return false
        if (p.id != id) return false
        p.resposta.complete(resposta)
        return true
    }

    // ---------------- perguntar a você ----------------
    private suspend fun perguntar(tipo: String, pergunta: String, detalhes: String = ""): String? {
        val p = Pendente(ids.getAndIncrement(), tipo, pergunta, detalhes)
        atualizar { it.copy(pendente = p, etapa = if (tipo == "confirmar") "esperando sua confirmação" else "esperando sua resposta") }
        notificarPendente(p)
        val r = withTimeoutOrNull(180_000) { p.resposta.await() }
        atualizar { it.copy(pendente = null) }
        cancelarNotificacao()
        return r
    }

    private suspend fun confirmar(pergunta: String, detalhes: String): Boolean {
        val r = perguntar("confirmar", pergunta, detalhes)?.let { Texto.semAcento(it) } ?: return false
        return Regex("\\b(sim|s|ok|pode|confirmo|confirma|manda|yes|bora|aprovar|aprovo)\\b").containsMatchIn(r) &&
            !Regex("\\b(nao|n|no|cancela|para)\\b").containsMatchIn(r)
    }

    private fun notificarPendente(p: Pendente) {
        val nm = app.getSystemService(NotificationManager::class.java)
        val abrir = PendingIntent.getActivity(app, 0, Intent(app, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), PendingIntent.FLAG_IMMUTABLE)
        val b = NotificationCompat.Builder(app, TanyaApp.CANAL_CONFIRMAR)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle(if (p.tipo == "confirmar") "Tanya pede confirmação" else "Tanya pergunta")
            .setContentText(p.pergunta)
            .setStyle(NotificationCompat.BigTextStyle().bigText(p.pergunta + if (p.detalhes.isNotBlank()) "\n" + p.detalhes else ""))
            .setContentIntent(abrir)
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setAutoCancel(true)
        if (p.tipo == "confirmar") {
            b.addAction(0, "Sim", ActionReceiver.pi(app, p.id, "sim"))
            b.addAction(0, "Não", ActionReceiver.pi(app, p.id, "nao"))
        }
        b.addAction(0, "Parar tarefa", ActionReceiver.pi(app, p.id, "parar"))
        try { nm.notify(10, b.build()) } catch (e: SecurityException) { }
    }

    private fun cancelarNotificacao() {
        app.getSystemService(NotificationManager::class.java).cancel(10)
    }

    // ---------------- o fluxo principal ----------------
    private suspend fun executar(objetivo: String, aprender: Boolean, rotina: Boolean): Triple<Boolean, String, List<Acao>> {
        val habilidades = app.db.habilidades().lista()
        atualizar { it.copy(etapa = "planejando") }
        val plano = Planejador.planejar(gemini, objetivo, habilidades, Papel.candidatas(app).size)
        atualizar { it.copy(plano = plano.etapas, permissoes = plano.permissoes, habilidade = plano.habilidade ?: "") }
        log("Plano: ${plano.etapas.joinToString(" > ")}")

        // 1) habilidade conhecida
        val hab = plano.habilidade?.let { c -> habilidades.firstOrNull { it.caminho == c } }
        if (hab != null && !aprender) {
            log("Usando habilidade conhecida: ${hab.caminho}")
            val r = if (hab.nativa) Habilidades.nativa(this, hab, plano.parametros, objetivo)
            else repetir(hab, plano.parametros, rotina)
            if (r.first) {
                app.db.habilidades().salvar(hab.copy(sucessos = hab.sucessos + 1, ultimaValidacao = System.currentTimeMillis(),
                    precisaRevalidar = false))
                return r
            }
            app.db.habilidades().salvar(hab.copy(falhas = hab.falhas + 1, precisaRevalidar = !hab.nativa))
            if (hab.nativa) return r
            log("A habilidade falhou (${r.second}). Vou descobrir de novo pela tela.")
        }

        // 2) agente olhando a tela
        val r = agente(objetivo, plano.etapas, supervisionado = aprender, rotina = rotina)
        if (r.first && (aprender || r.third.size >= 2)) {
            val existente = hab?.takeIf { !it.nativa }
            val nova = Habilidade(
                caminho = existente?.caminho ?: ("aprendidas/" + Texto.semAcento(objetivo).replace(Regex("[^a-z0-9]+"), "_").trim('_').take(40)),
                nome = existente?.nome ?: objetivo,
                objetivo = objetivo,
                apps = r.third.mapNotNull { if (it.tipo == "open_app") it.alvo else null }.joinToString(","),
                permissoes = plano.permissoes.joinToString(","),
                passosJson = Acao.listaJson(r.third),
                condicoesIniciais = "aparelho desbloqueado; serviço de acessibilidade ativo",
                resultadoEsperado = plano.etapas.lastOrNull() ?: objetivo,
                verificacao = r.second,
                tratamentoErros = "se um elemento sumir: refazer pelo agente e pedir nova validação",
                ultimaValidacao = System.currentTimeMillis(),
                sucessos = (existente?.sucessos ?: 0) + 1,
            )
            app.db.habilidades().salvar(nova)
            log("Aprendi o procedimento: ${nova.caminho}")
        }
        return r
    }

    /** Executa uma habilidade aprendida passo a passo, conferindo cada etapa. */
    suspend fun repetir(h: Habilidade, parametros: Map<String, String>, rotina: Boolean = false): Triple<Boolean, String, List<Acao>> {
        val acc = TanyaAccessibility.atual ?: return Triple(false, "Ative a acessibilidade da Tanya.", emptyList())
        val passos = Acao.lista(h.passosJson).map { a ->
            var t = a.texto
            var al = a.alvo
            parametros.forEach { (k, v) -> t = t.replace("{{$k}}", v); al = al.replace("{{$k}}", v) }
            a.copy(texto = t, alvo = al)
        }
        val feitas = mutableListOf<Acao>()
        for ((i, a) in passos.withIndex()) {
            atualizar { it.copy(etapa = "passo ${i + 1} de ${passos.size}: ${a.resumo()}") }
            if (a.tipo == "done") return Triple(true, a.texto.ifBlank { h.verificacao.ifBlank { "Feito." } }, feitas)
            val r = agir(a, acc.tela(), rotina) ?: return Triple(false, "Você não autorizou: ${a.resumo()}", feitas)
            log("${a.resumo()} -> ${r.second}")
            if (!r.first) return Triple(false, "o passo \"${a.resumo()}\" não funcionou: ${r.second}", feitas)
            feitas += a
        }
        return Triple(true, h.verificacao.ifBlank { "Feito." }, feitas)
    }

    /** O agente: olha a tela, decide UMA ação, confere, repete. */
    private suspend fun agente(objetivo: String, plano: List<String>, supervisionado: Boolean, rotina: Boolean): Triple<Boolean, String, List<Acao>> {
        val acc = TanyaAccessibility.atual
            ?: return Triple(false, "Ative o serviço de acessibilidade da Tanya (Ajustes > Acessibilidade).", emptyList())
        val guarda = GuardaRepeticao()
        val historico = mutableListOf<String>()
        val feitas = mutableListOf<Acao>()
        repeat(MAX_PASSOS) { passo ->
            acc.esperarCalmo()
            val tela = acc.tela()
            atualizar { it.copy(app = tela.pacote, etapa = "olhando a tela (passo ${passo + 1})") }
            val pouco = tela.nos.count { it.texto.isNotBlank() || it.desc.isNotBlank() } < 4
            val img = if (pouco) Print.png() else null
            val pedido = Planejador.pedidoPasso(objetivo, plano, historico, tela, Papel.candidatas(app).size, img != null)
            val acao = Planejador.proximaAcao(gemini, pedido, img)
                ?: return Triple(false, "Não entendi a resposta da IA para o próximo passo.", feitas)
            log("Decidi: ${acao.resumo()}${if (acao.motivo.isNotBlank()) " — " + acao.motivo.take(80) else ""}")
            when (acao.tipo) {
                "done" -> return Triple(true, acao.texto.ifBlank { "Concluído." }, feitas + acao)
                "fail" -> return Triple(false, acao.texto.ifBlank { "Não consegui." }, feitas)
            }
            val antes = tela.assinatura
            val r = agir(acao, tela, rotina, forcarConfirmacao = supervisionado)
            if (r == null) {
                historico += "${acao.resumo()} -> RECUSADO por ele"
                if (acao.tipo in Seguranca.TIPOS_SEMPRE_CONFIRMAR) return Triple(false, "Você não autorizou: ${acao.resumo()}", feitas)
                return@repeat
            }
            acc.esperarCalmo()
            val depois = acc.tela()
            val mudou = depois.assinatura != antes || r.first && acao.tipo !in setOf("ui_click", "ui_type", "ui_scroll", "tap_xy")
            historico += "${acao.resumo()} -> ${r.second}${if (!mudou) " (a tela não mudou)" else ""}"
            log("${acao.resumo()} -> ${r.second}")
            if (r.first) feitas += acao
            guarda.registrar(acao, mudou)?.let { motivo ->
                return Triple(false, "Parei para não ficar em círculos: $motivo. Pode me orientar?", feitas)
            }
        }
        return Triple(false, "Cheguei ao limite de $MAX_PASSOS passos sem terminar.", feitas)
    }

    /**
     * Faz UMA ação, com as regras de segurança e de autonomia.
     * Devolve (deu certo, mensagem), ou null se você não autorizou.
     */
    suspend fun agir(a: Acao, tela: Tela, rotina: Boolean = false, forcarConfirmacao: Boolean = false): Pair<Boolean, String>? {
        Seguranca.motivoRecusa(a, tela.pacote, tela.temSenha)?.let { return false to "não faço isso sozinha: $it" }
        val nivel = app.prefs.nivelAutonomia
        val motivo = Seguranca.motivoConfirmacao(a, tela.pacote)
        val rotineira = a.tipo in setOf("done", "fail", "wait", "ask_user", "device_info")
        val precisa = !rotineira && (motivo != null || forcarConfirmacao || nivel == 1 ||
            (nivel >= 2 && a.tipo !in app.prefs.autorizadas))
        if (precisa) {
            val detalhes = when (a.tipo) {
                "send_whatsapp", "send_sms" -> "Para: ${a.alvo}\nMensagem: ${a.texto}"
                "set_wallpaper" -> "Imagem: ${a.alvo.ifBlank { "a escolhida" }}\nTela: ${a.extra.ifBlank { "ambas" }}"
                else -> a.motivo
            }
            val pergunta = "Posso ${descrever(a)}?" + (motivo?.let { " (importante: $it)" } ?: "")
            if (!confirmar(pergunta, detalhes)) return null
        }
        atualizar { it.copy(etapa = descrever(a)) }
        return Executor.fazer(app, this, a, tela)
    }

    suspend fun perguntarUsuario(pergunta: String): String? = perguntar("pergunta", pergunta)

    fun descrever(a: Acao): String = when (a.tipo) {
        "open_app" -> "abrir o app ${a.alvo}"
        "open_url" -> "abrir o link ${a.alvo.take(60)}"
        "open_settings" -> "abrir as configurações de ${a.alvo}"
        "ui_click" -> "tocar em \"${a.alvo}\""
        "ui_type" -> "escrever \"${a.texto.take(50)}\"" + if (a.alvo.isNotBlank()) " em \"${a.alvo}\"" else ""
        "ui_scroll" -> "rolar a tela"
        "back" -> "voltar"
        "home" -> "ir para a tela inicial"
        "send_whatsapp" -> "mandar no WhatsApp para ${a.alvo}: \"${a.texto.take(80)}\""
        "send_sms" -> "mandar SMS para ${a.alvo}: \"${a.texto.take(80)}\""
        "set_wallpaper" -> "trocar o papel de parede (${a.extra.ifBlank { "ambas as telas" }})"
        "media" -> "controlar a música (${a.alvo})"
        "search_pinterest" -> "pesquisar \"${a.texto}\" no Pinterest"
        "tap_xy" -> "tocar no ponto ${a.alvo} da tela"
        else -> a.resumo()
    }

    companion object {
        const val MAX_PASSOS = 25
    }
}

/** Executa as ações de verdade e devolve um resultado verificável. */
object Executor {
    suspend fun fazer(c: Context, runner: TaskRunner, a: Acao, tela: Tela): Pair<Boolean, String> {
        val acc = TanyaAccessibility.atual
        return when (a.tipo) {
            "open_app" -> {
                val pac = Aparelho.abrirApp(c, a.alvo) ?: return false to "não achei o app \"${a.alvo}\""
                for (i in 0 until 16) {
                    delay(250)
                    if (acc == null || acc.tela().pacote == pac) return true to "abri $pac (confirmado na tela)"
                }
                false to "mandei abrir $pac mas ele não apareceu na tela"
            }
            "open_url" -> if (Aparelho.abrirUrl(c, a.alvo)) true to "link aberto" else false to "nenhum app abre esse link"
            "open_settings" -> if (Aparelho.abrirConfig(c, a.alvo)) true to "configurações abertas" else false to "abri as configurações gerais"
            "ui_click" -> {
                acc ?: return false to "acessibilidade desligada"
                val no = acc.achar(tela, a.alvo) ?: return false to "não achei \"${a.alvo}\" na tela"
                if (acc.clicar(no)) true to "toquei em \"${no.rotulo()}\"" else false to "o toque não funcionou"
            }
            "ui_type" -> {
                acc ?: return false to "acessibilidade desligada"
                val no = acc.achar(tela, a.alvo, editavel = true) ?: return false to "não achei campo de texto"
                if (!acc.digitar(no, a.texto)) return false to "o campo não aceitou o texto"
                delay(300)
                val conf = acc.tela().nos.any { it.editavel && it.texto.contains(a.texto.take(20)) }
                if (conf) true to "escrevi e conferi o texto no campo" else true to "escrevi (o app esconde o texto do campo)"
            }
            "ui_scroll" -> {
                acc ?: return false to "acessibilidade desligada"
                val no = if (a.alvo.isNotBlank()) acc.achar(tela, a.alvo) else null
                val frente = !Texto.semAcento(a.extra + a.texto).let { it.contains("cima") || it.contains("up") || it.contains("tras") }
                if (acc.rolar(no, frente, tela)) true to "rolei" else false to "nada para rolar"
            }
            "back", "home", "recents", "notifications" ->
                if (acc?.global(a.tipo) == true) true to "ok" else false to "acessibilidade desligada"
            "wait" -> {
                delay((a.alvo.toLongOrNull() ?: a.texto.toLongOrNull() ?: 1500).coerceIn(200, 8000))
                true to "esperei"
            }
            "tap_xy" -> {
                acc ?: return false to "acessibilidade desligada"
                val p = a.alvo.split(",").mapNotNull { it.trim().toFloatOrNull() }
                if (p.size != 2) return false to "coordenadas inválidas"
                val m = c.resources.displayMetrics
                val x = if (p[0] <= 1f) p[0] * m.widthPixels else p[0]
                val y = if (p[1] <= 1f) p[1] * m.heightPixels else p[1]
                if (acc.tocar(x, y)) true to "toquei no ponto" else false to "o toque falhou"
            }
            "set_wallpaper" -> {
                val arq = escolherImagem(c, a.alvo) ?: return false to "não tenho a imagem (compartilhe uma imagem para a Tanya)"
                val r = Papel.aplicar(c, arq, a.extra.ifBlank { "ambas" }, estilo = a.texto, origem = a.alvo)
                r.ok to r.mensagem
            }
            "send_whatsapp", "send_sms" -> {
                val ct = Mensagens.acharContato(c, a.alvo) ?: return false to "não achei o contato \"${a.alvo}\""
                if (a.tipo == "send_sms") Mensagens.enviarSms(c, ct.numero, a.texto)
                else Mensagens.enviarWhatsapp(c, ct.numero, a.texto)
            }
            "media" -> true to TanyaNotificationListener.midia(c, a.alvo.ifBlank { "toggle" })
            "search_pinterest" -> {
                val q = Uri.encode(a.texto.ifBlank { a.alvo })
                val ok = Aparelho.abrirUrl(c, "pinterest://search/pins/?q=$q", "com.pinterest") ||
                    Aparelho.abrirUrl(c, "https://br.pinterest.com/search/pins/?q=$q")
                if (ok) true to "Pinterest aberto com a busca. Para escolher: abrir um pin, tocar em Compartilhar e escolher " +
                    "\"Mandar para a Tanya\"; a imagem vira uma opção de papel de parede."
                else false to "não consegui abrir o Pinterest"
            }
            "device_info" -> true to Aparelho.info(c).toString()
            "ask_user" -> {
                val r = runner.perguntarUsuario(a.texto.ifBlank { a.alvo })
                if (r == null) false to "ele não respondeu" else true to "ele respondeu: $r"
            }
            else -> false to "ação desconhecida: ${a.tipo}"
        }
    }

    /** "ultima" / "candidata:2" / caminho / link. */
    suspend fun escolherImagem(c: Context, alvo: String): File? {
        val cands = Papel.candidatas(c)
        val a = alvo.trim().lowercase()
        Regex("(\\d+)").find(a)?.takeIf { a.startsWith("candidata") || a.startsWith("opcao") || a.startsWith("opção") }
            ?.let { return cands.getOrNull(it.groupValues[1].toInt() - 1) }
        if (a.startsWith("http")) return Papel.baixar(c, alvo.trim())
        if (a.startsWith("/") && File(alvo.trim()).exists()) return File(alvo.trim())
        return cands.firstOrNull()
    }
}
