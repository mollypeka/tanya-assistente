package com.mollypeka.tanya.device.ui

import android.Manifest
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Tab
import androidx.compose.material3.TabRow
import androidx.compose.material3.ScrollableTabRow
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.mollypeka.tanya.device.TanyaApp
import com.mollypeka.tanya.device.access.TanyaAccessibility
import com.mollypeka.tanya.device.bridge.BridgeService
import com.mollypeka.tanya.device.capture.CaptureService
import com.mollypeka.tanya.device.data.Rotina
import com.mollypeka.tanya.device.mic.MicService
import android.content.pm.PackageManager
import android.widget.Toast
import androidx.compose.material3.Switch
import com.mollypeka.tanya.device.notif.TanyaNotificationListener
import com.mollypeka.tanya.device.wallpaper.Papel
import kotlinx.coroutines.launch
import java.io.File

private val Verde = Color(0xFF3CFF96)
private val Rosa = Color(0xFFFA2670)
private val Fundo = Color(0xFF0D0B10)
private val Cartao = Color(0xFF1A1620)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        BridgeService.iniciar(this)
        val perms = mutableListOf(Manifest.permission.RECORD_AUDIO, Manifest.permission.READ_CONTACTS, Manifest.permission.SEND_SMS)
        if (Build.VERSION.SDK_INT >= 33) perms += listOf(Manifest.permission.POST_NOTIFICATIONS, Manifest.permission.READ_MEDIA_IMAGES)
        requestPermissions(perms.toTypedArray(), 1)
        ligarOuvido()
        setContent {
            MaterialTheme(colorScheme = darkColorScheme(primary = Verde, secondary = Rosa, background = Fundo, surface = Cartao)) {
                Tela()
            }
        }
    }

    override fun onResume() {
        super.onResume()
        ligarOuvido()  // o Android só deixa ligar o microfone com o app na tela
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        ligarOuvido()
    }

    private fun ligarOuvido() {
        if (TanyaApp.instance.prefs.ouvidoLigado &&
            checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
            MicService.iniciar(this)
        }
    }
}

@Composable
private fun Tela() {
    var aba by remember { mutableIntStateOf(0) }
    val abas = listOf("Chat", "Tarefas", "Habilidades", "Papéis", "Ajustes")
    val chat = aba == 0
    Column(Modifier.fillMaxSize().background(if (chat) Color(0xFF262624) else Fundo)) {
        ScrollableTabRow(selectedTabIndex = aba, containerColor = if (chat) Color(0xFF262624) else Fundo,
            contentColor = if (chat) Color(0xFFD97757) else Verde, edgePadding = 8.dp) {
            abas.forEachIndexed { i, t -> Tab(selected = aba == i, onClick = { aba = i }, text = { Text(t) }) }
        }
        when (aba) {
            0 -> ChatTela()
            1 -> Painel()
            2 -> HabilidadesTela()
            3 -> PapeisTela()
            else -> Ajustes()
        }
    }
}

@Composable
private fun Bloco(titulo: String, conteudo: @Composable () -> Unit) {
    Card(colors = CardDefaults.cardColors(containerColor = Cartao), modifier = Modifier.fillMaxWidth().padding(vertical = 6.dp)) {
        Column(Modifier.padding(12.dp)) {
            Text(titulo, color = Verde, fontWeight = FontWeight.Bold)
            Spacer(Modifier.height(6.dp))
            conteudo()
        }
    }
}

@Composable
private fun Painel() {
    val runner = TanyaApp.instance.runner
    val est by runner.estado.collectAsState()
    var pedido by remember { mutableStateOf("") }
    var resposta by remember { mutableStateOf("") }
    Column(Modifier.fillMaxSize().padding(horizontal = 16.dp).verticalScroll(rememberScrollState())) {
        Bloco("Pedir uma tarefa") {
            OutlinedTextField(pedido, { pedido = it }, Modifier.fillMaxWidth(),
                placeholder = { Text("ex.: troque meu papel de parede pela imagem que mandei") })
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(top = 8.dp)) {
                Button({ if (pedido.isNotBlank()) runner.iniciar(pedido) }, enabled = !est.ativa) { Text("Fazer") }
                OutlinedButton({ if (pedido.isNotBlank()) runner.iniciar(pedido, aprender = true) }, enabled = !est.ativa) {
                    Text("Aprender (supervisionado)")
                }
            }
        }
        est.pendente?.let { p ->
            Card(colors = CardDefaults.cardColors(containerColor = Color(0xFF2A1020)), modifier = Modifier.fillMaxWidth().padding(vertical = 6.dp)) {
                Column(Modifier.padding(12.dp)) {
                    Text(if (p.tipo == "confirmar") "Confirmação" else "Pergunta", color = Rosa, fontWeight = FontWeight.Bold)
                    Text(p.pergunta, color = Color.White)
                    if (p.detalhes.isNotBlank()) Text(p.detalhes, color = Color.LightGray, fontSize = 13.sp)
                    if (p.tipo == "confirmar") {
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(top = 8.dp)) {
                            Button({ runner.responder(p.id, "sim") }) { Text("Sim") }
                            OutlinedButton({ runner.responder(p.id, "nao") }) { Text("Não") }
                        }
                    } else {
                        OutlinedTextField(resposta, { resposta = it }, Modifier.fillMaxWidth())
                        Button({ runner.responder(p.id, resposta); resposta = "" }, Modifier.padding(top = 6.dp)) { Text("Responder") }
                    }
                }
            }
        }
        Bloco("Tarefa atual") {
            Linha("Pedido", est.objetivo.ifBlank { "nenhuma" })
            Linha("App", est.app.ifBlank { "-" })
            Linha("Etapa", est.etapa.ifBlank { "-" })
            if (est.habilidade.isNotBlank()) Linha("Habilidade", est.habilidade)
            if (est.plano.isNotEmpty()) Linha("Plano", est.plano.joinToString(" > "))
            if (est.permissoes.isNotEmpty()) Linha("Permissões", est.permissoes.joinToString(", "))
            if (est.resultado.isNotBlank()) Text("Resultado: ${est.resultado}", color = Verde)
            if (est.erro.isNotBlank()) Text("Erro: ${est.erro}", color = Rosa)
            if (est.ativa) Button({ runner.parar() }, colors = ButtonDefaults.buttonColors(containerColor = Rosa),
                modifier = Modifier.padding(top = 8.dp)) { Text("Parar tarefa") }
        }
        Bloco("Ações realizadas") {
            est.acoes.takeLast(25).reversed().forEach { Text("• $it", color = Color.LightGray, fontSize = 13.sp) }
            if (est.acoes.isEmpty()) Text("nada ainda", color = Color.Gray)
        }
    }
}

@Composable
private fun Linha(rotulo: String, valor: String) {
    Row { Text("$rotulo: ", color = Color.Gray, fontSize = 14.sp); Text(valor, color = Color.White, fontSize = 14.sp) }
}

@Composable
private fun HabilidadesTela() {
    val app = TanyaApp.instance
    val lista by app.db.habilidades().todas().collectAsState(initial = emptyList())
    val escopo = rememberCoroutineScope()
    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
        items(lista, key = { it.caminho }) { h ->
            Bloco(h.caminho) {
                Text(h.objetivo, color = Color.White)
                Text("sucessos ${h.sucessos} · falhas ${h.falhas}" + (if (h.nativa) " · nativa" else "") +
                    (if (h.precisaRevalidar) " · PRECISA REVALIDAR" else ""), color = Color.Gray, fontSize = 13.sp)
                if (h.ultimaValidacao > 0) Text("validada em " + java.text.SimpleDateFormat("dd/MM HH:mm", java.util.Locale("pt", "BR"))
                    .format(java.util.Date(h.ultimaValidacao)), color = Color.Gray, fontSize = 12.sp)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(top = 6.dp)) {
                    OutlinedButton({ app.runner.iniciar(h.objetivo) }) { Text("Testar") }
                    if (!h.nativa) OutlinedButton({ escopo.launch { app.db.habilidades().apagar(h.caminho) } }) { Text("Apagar") }
                }
            }
        }
    }
}

@Composable
private fun PapeisTela() {
    val c = LocalContext.current
    val app = TanyaApp.instance
    val est by app.runner.estado.collectAsState()
    val historico by app.db.papeis().todos().collectAsState(initial = emptyList())
    val escopo = rememberCoroutineScope()
    var msg by remember { mutableStateOf("") }
    val candidatas = remember(est.candidatas) { Papel.candidatas(c) }
    Column(Modifier.fillMaxSize().padding(horizontal = 16.dp).verticalScroll(rememberScrollState())) {
        Text("Para mandar imagens: no Pinterest (ou galeria, navegador...) toque em Compartilhar > Mandar para a Tanya.",
            color = Color.Gray, fontSize = 13.sp, modifier = Modifier.padding(vertical = 8.dp))
        if (msg.isNotBlank()) Text(msg, color = Verde)
        Bloco("Opções recebidas (${candidatas.size})") {
            LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                items(candidatas) { f ->
                    Column {
                        Miniatura(f)
                        listOf("inicio" to "Início", "bloqueio" to "Bloqueio", "ambas" to "Ambas").forEach { (t, r) ->
                            OutlinedButton({
                                escopo.launch { msg = Papel.aplicar(c, f, t, origem = "opções").mensagem }
                            }, Modifier.width(120.dp)) { Text(r, fontSize = 12.sp) }
                        }
                    }
                }
            }
        }
        Bloco("Histórico e favoritos") {
            historico.take(20).forEach { p ->
                Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                    Miniatura(File(p.arquivo), 60)
                    Column(Modifier.padding(start = 8.dp)) {
                        Text("${p.tela} ${p.estilo}".trim(), color = Color.White, fontSize = 13.sp)
                        Row {
                            OutlinedButton({ escopo.launch { app.db.papeis().atualizar(p.copy(favorito = !p.favorito)) } }) {
                                Text(if (p.favorito) "★ favorito" else "☆ favoritar", fontSize = 12.sp)
                            }
                            OutlinedButton({ escopo.launch { msg = Papel.aplicar(c, File(p.arquivo), "ambas", p.estilo, "histórico").mensagem } }) {
                                Text("Usar de novo", fontSize = 12.sp)
                            }
                        }
                    }
                }
            }
            if (historico.isEmpty()) Text("nenhum ainda", color = Color.Gray)
        }
    }
}

@Composable
private fun Miniatura(f: File, tamanho: Int = 120) {
    val bmp = remember(f.path) {
        BitmapFactory.decodeFile(f.path, BitmapFactory.Options().apply { inSampleSize = 8 })
    }
    if (bmp != null) Image(bmp.asImageBitmap(), null, Modifier.size(tamanho.dp, (tamanho * 1.6).dp), contentScale = ContentScale.Crop)
}

@Composable
private fun Ajustes() {
    val c = LocalContext.current
    val prefs = TanyaApp.instance.prefs
    var chave by remember { mutableStateOf(prefs.geminiKey) }
    var nivel by remember { mutableIntStateOf(prefs.nivelAutonomia) }
    var token by remember { mutableStateOf(prefs.tokenPonte) }
    val escopo = rememberCoroutineScope()
    val rotinas by TanyaApp.instance.db.rotinas().todas().collectAsState(initial = emptyList())
    var rNome by remember { mutableStateOf("") }
    var rHora by remember { mutableStateOf("08:00") }
    Column(Modifier.fillMaxSize().padding(horizontal = 16.dp).verticalScroll(rememberScrollState())) {
        Bloco("Permissões (toque para abrir)") {
            Permissao("Acessibilidade (ler a tela e tocar)", TanyaAccessibility.atual != null) {
                c.startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
            }
            Text("Se o Android disser \"configuração restrita\": Configurações > Apps > Tanya Device > ⋮ > " +
                "Permitir configurações restritas, e tente de novo.", color = Color.Gray, fontSize = 12.sp)
            Permissao("Notificações e mídia", TanyaNotificationListener.atual != null) {
                c.startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS))
            }
            Permissao("Captura de tela (plano B)", CaptureService.atual != null || Build.VERSION.SDK_INT >= 30 && TanyaAccessibility.atual != null) {
                CaptureService.pedirPermissao(c)
            }
            Permissao("Contatos, SMS, imagens, avisos", false) {
                c.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + c.packageName)))
            }
            Permissao("Bateria sem restrição (não ser fechado)", false) {
                c.startActivity(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))
            }
        }
        Bloco("Ouvido da Tanya (microfone fora do Termux)") {
            var ouvido by remember { mutableStateOf(prefs.ouvidoLigado) }
            Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                Switch(ouvido, {
                    ouvido = it
                    prefs.ouvidoLigado = it
                    if (it) {
                        if (c.checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
                            (c as? ComponentActivity)?.requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), 2)
                        }
                        MicService.iniciar(c)
                        Toast.makeText(c, "Ouvido ligado", Toast.LENGTH_SHORT).show()
                    } else {
                        MicService.parar(c)
                        Toast.makeText(c, "Ouvido desligado", Toast.LENGTH_SHORT).show()
                    }
                })
                Text(if (ouvido) "  Ligado: a Tanya te ouve com o celular em qualquer app" else "  Desligado",
                    color = Color.White, fontSize = 14.sp)
            }
            Text("Precisa do token abaixo no Termux (TANYA_DEVICE_TOKEN). Se o celular reiniciar, abra este app uma vez " +
                "para o ouvido voltar.", color = Color.Gray, fontSize = 12.sp)
        }
        Bloco("Chave do Gemini (a mesma da Tanya)") {
            OutlinedTextField(chave, { chave = it }, Modifier.fillMaxWidth(), singleLine = true)
            Button({
                prefs.geminiKey = chave
                Toast.makeText(c, if (chave.isBlank()) "Chave apagada" else "Chave salva ✔", Toast.LENGTH_SHORT).show()
            }, Modifier.padding(top = 6.dp)) { Text("Salvar") }
        }
        Bloco("Chat e voz") {
            var fish by remember { mutableStateOf(prefs.fishKey) }
            var vozId by remember { mutableStateOf(prefs.fishVoz) }
            Text("Com a Tanya do Termux ligada, a voz sai pelo Termux. Com o Termux desligado, o app fala " +
                "com a voz Fish abaixo.", color = Color.Gray, fontSize = 12.sp)
            Text("Chave do Fish Audio (sk-fish-...)", color = Color.Gray, fontSize = 12.sp)
            OutlinedTextField(fish, { fish = it }, Modifier.fillMaxWidth(), singleLine = true)
            Text("Voice ID", color = Color.Gray, fontSize = 12.sp)
            OutlinedTextField(vozId, { vozId = it }, Modifier.fillMaxWidth(), singleLine = true)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(top = 6.dp)) {
                Button({
                    prefs.fishKey = fish
                    prefs.fishVoz = vozId
                    Toast.makeText(c, "Voz salva ✔", Toast.LENGTH_SHORT).show()
                }) { Text("Salvar voz") }
                OutlinedButton({
                    com.mollypeka.tanya.device.chat.Chat.limpar()
                    Toast.makeText(c, "Conversa apagada do app", Toast.LENGTH_SHORT).show()
                }) { Text("Limpar conversa") }
            }
        }
        Bloco("IAs reservas (quando o Gemini bate o limite)") {
            var groq by remember { mutableStateOf(prefs.groqKey) }
            var or by remember { mutableStateOf(prefs.openrouterKey) }
            Text("Chave do Groq (console.groq.com/keys)", color = Color.Gray, fontSize = 12.sp)
            OutlinedTextField(groq, { groq = it }, Modifier.fillMaxWidth(), singleLine = true)
            Text("Chave do OpenRouter (opcional, openrouter.ai/keys)", color = Color.Gray, fontSize = 12.sp)
            OutlinedTextField(or, { or = it }, Modifier.fillMaxWidth(), singleLine = true)
            Button({
                prefs.groqKey = groq
                prefs.openrouterKey = or
                Toast.makeText(c, "Reservas salvas ✔", Toast.LENGTH_SHORT).show()
            }, Modifier.padding(top = 6.dp)) { Text("Salvar reservas") }
        }
        Bloco("Nível de autonomia") {
            listOf(
                1 to "1 — Assistido: pede confirmação antes de cada ação",
                2 to "2 — Autonomia controlada: ações comuns sozinha, confirma as importantes",
                3 to "3 — Rotinas autorizadas: também roda rotinas agendadas",
            ).forEach { (n, t) ->
                Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                    RadioButton(nivel == n, { nivel = n; prefs.nivelAutonomia = n })
                    Text(t, color = Color.White, fontSize = 14.sp)
                }
            }
            Text("Enviar mensagens, pagar, comprar, apagar, publicar, compartilhar dados, segurança e permissões " +
                "sempre pedem confirmação, em qualquer nível.", color = Color.Gray, fontSize = 12.sp)
        }
        Bloco("Ligação com a Tanya do Termux") {
            Text("Token: $token", color = Color.White, fontSize = 13.sp)
            Text("No Termux: echo 'export TANYA_DEVICE_TOKEN=\"$token\"' >> ~/.bashrc", color = Color.Gray, fontSize = 12.sp)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton({
                    val cm = c.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                    cm.setPrimaryClip(ClipData.newPlainText("comando", "sed -i '/TANYA_DEVICE_TOKEN/d' ~/.bashrc; echo 'export TANYA_DEVICE_TOKEN=\"$token\"' >> ~/.bashrc && source ~/.bashrc"))
                    Toast.makeText(c, "Comando copiado: cole no Termux", Toast.LENGTH_SHORT).show()
                }) { Text("Copiar comando") }
                OutlinedButton({ prefs.novoToken(); token = prefs.tokenPonte }) { Text("Trocar token") }
            }
        }
        Bloco("Rotinas (nível 3)") {
            rotinas.forEach { r ->
                Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                    Text("%02d:%02d  %s".format(r.hora, r.minuto, r.nome), color = Color.White, modifier = Modifier.weight(1f))
                    OutlinedButton({ escopo.launch { TanyaApp.instance.db.rotinas().apagar(r.id) } }) { Text("Apagar", fontSize = 12.sp) }
                }
            }
            OutlinedTextField(rNome, { rNome = it }, Modifier.fillMaxWidth(), placeholder = { Text("o que fazer (ex.: pausar a música)") })
            OutlinedTextField(rHora, { rHora = it }, Modifier.fillMaxWidth(), placeholder = { Text("HH:MM") })
            Button({
                val p = rHora.split(":").mapNotNull { it.trim().toIntOrNull() }
                if (rNome.isNotBlank() && p.size == 2) escopo.launch {
                    TanyaApp.instance.db.rotinas().inserir(Rotina(nome = rNome, objetivo = rNome, hora = p[0], minuto = p[1]))
                    rNome = ""
                }
            }, Modifier.padding(top = 6.dp)) { Text("Adicionar rotina") }
            Text("Rotinas com ações importantes mandam uma notificação pedindo confirmação.", color = Color.Gray, fontSize = 12.sp)
        }
        Spacer(Modifier.height(24.dp))
    }
}

@Composable
private fun Permissao(nome: String, ok: Boolean, abrir: () -> Unit) {
    Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically, modifier = Modifier.fillMaxWidth().padding(vertical = 2.dp)) {
        Text(if (ok) "✓" else "•", color = if (ok) Verde else Rosa, modifier = Modifier.width(20.dp))
        Text(nome, color = Color.White, fontSize = 14.sp, modifier = Modifier.weight(1f))
        OutlinedButton(abrir) { Text("Abrir", fontSize = 12.sp) }
    }
}
