package com.mollypeka.tanya.device.ui

import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.mollypeka.tanya.device.TanyaApp
import com.mollypeka.tanya.device.chat.Chat
import com.mollypeka.tanya.device.chat.Msg

// cores no estilo de um chat de IA escuro e quente
private val CFundo = Color(0xFF262624)
private val CCaixa = Color(0xFF30302E)
private val CBorda = Color(0xFF45443F)
private val CBalao = Color(0xFF141413)
private val CTexto = Color(0xFFE8E6DC)
private val CTextoVoce = Color(0xFFF2F0E8)
private val CCinza = Color(0xFF9C9A92)
private val CDestaque = Color(0xFFD97757)
private val CCodigo = Color(0xFF1E1E1C)

@Composable
fun ChatTela() {
    val c = LocalContext.current
    LaunchedEffect(Unit) { Chat.carregar(c) }
    DisposableEffect(Unit) {
        Chat.ligar()
        onDispose { Chat.desligar() }
    }
    val msgs by Chat.msgs.collectAsState()
    val online by Chat.online.collectAsState()
    val pensando by Chat.pensando.collectAsState()
    val motivo by Chat.motivo.collectAsState()
    val prefs = TanyaApp.instance.prefs
    var voz by remember { mutableStateOf(prefs.chatVoz) }
    var texto by remember { mutableStateOf("") }
    val lista = rememberLazyListState()
    LaunchedEffect(msgs.size, pensando) {
        if (msgs.isNotEmpty()) lista.animateScrollToItem(msgs.size - 1 + if (pensando) 1 else 0)
    }

    Column(Modifier.fillMaxSize().background(CFundo)) {
        // topo: nome, de onde ela está respondendo, voz
        Row(Modifier.fillMaxWidth().padding(16.dp, 10.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Tanya", color = CTexto, fontSize = 20.sp, fontFamily = FontFamily.Serif)
                val (cor, rotulo) = when (online) {
                    true -> Color(0xFF7BC67E) to "conectada à Tanya do Termux"
                    false -> CDestaque to "Termux desligado: respondendo pelo app"
                    null -> CCinza to "procurando a Tanya..."
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(Modifier.size(7.dp).clip(CircleShape).background(cor))
                    Text("  $rotulo", color = CCinza, fontSize = 12.sp)
                }
                if (online == false && motivo.isNotBlank()) Text(motivo, color = CCinza, fontSize = 11.sp)
            }
            Text(if (voz) "voz ligada" else "só texto", color = if (voz) CDestaque else CCinza, fontSize = 13.sp,
                modifier = Modifier.clip(RoundedCornerShape(14.dp)).border(1.dp, CBorda, RoundedCornerShape(14.dp))
                    .clickable { voz = !voz; prefs.chatVoz = voz; if (!voz) Chat.calar() }
                    .padding(horizontal = 12.dp, vertical = 6.dp))
        }

        LazyColumn(Modifier.weight(1f).fillMaxWidth(), state = lista,
            contentPadding = androidx.compose.foundation.layout.PaddingValues(16.dp, 8.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp)) {
            if (msgs.isEmpty()) item {
                Text("Fale com a Tanya. Se ela estiver ligada no Termux, ela responde com a memória, as ações " +
                    "e a voz dela; o que você falar no microfone também aparece aqui.",
                    color = CCinza, fontSize = 14.sp, modifier = Modifier.padding(top = 40.dp))
            }
            items(msgs, key = { it.id }) { m -> Linha(m) }
            if (pensando) item { Pensando() }
        }

        // caixa de escrever
        Row(Modifier.fillMaxWidth().padding(12.dp, 6.dp, 12.dp, 12.dp)
            .clip(RoundedCornerShape(24.dp)).background(CCaixa).border(1.dp, CBorda, RoundedCornerShape(24.dp))
            .padding(start = 18.dp, end = 6.dp, top = 6.dp, bottom = 6.dp),
            verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.weight(1f).padding(vertical = 8.dp)) {
                if (texto.isEmpty()) Text("Fale com a Tanya", color = CCinza, fontSize = 16.sp)
                BasicTextField(texto, { texto = it }, Modifier.fillMaxWidth().heightIn(max = 140.dp),
                    textStyle = TextStyle(color = CTextoVoce, fontSize = 16.sp), cursorBrush = SolidColor(CDestaque))
            }
            val pode = texto.isNotBlank()
            Box(Modifier.size(40.dp).clip(CircleShape).background(if (pode) CDestaque else CBorda)
                .clickable(enabled = pode) { Chat.enviar(texto); texto = "" },
                contentAlignment = Alignment.Center) {
                Icon(Icons.AutoMirrored.Filled.Send, "enviar", tint = Color.White, modifier = Modifier.size(20.dp))
            }
        }
    }
}

@Composable
private fun Linha(m: Msg) {
    when (m.tipo) {
        "voce" -> Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
            SelectionContainer {
                Text(m.texto, color = CTextoVoce, fontSize = 16.sp, lineHeight = 22.sp,
                    modifier = Modifier.widthIn(max = 300.dp).clip(RoundedCornerShape(18.dp)).background(CBalao)
                        .padding(horizontal = 14.dp, vertical = 10.dp))
            }
        }
        "status" -> Text("·  ${m.texto}", color = CCinza, fontSize = 12.sp, fontStyle = FontStyle.Italic)
        else -> SelectionContainer { Markdown(m.texto) }
    }
}

@Composable
private fun Pensando() {
    val t = rememberInfiniteTransition(label = "pensando")
    val a by t.animateFloat(0.3f, 1f, infiniteRepeatable(tween(700), RepeatMode.Reverse), label = "a")
    Row(verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(10.dp).alpha(a).clip(CircleShape).background(CDestaque))
        Text("  pensando...", color = CCinza, fontSize = 13.sp, fontStyle = FontStyle.Italic)
    }
}

/** Markdown simples: **negrito**, `código`, blocos ``` e listas. */
@Composable
private fun Markdown(texto: String) {
    val partes = texto.split("```")
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        partes.forEachIndexed { i, p ->
            if (i % 2 == 1) {
                val codigo = p.substringAfter('\n', p).trimEnd()
                Box(Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(CCodigo)
                    .border(1.dp, CBorda, RoundedCornerShape(10.dp))
                    .horizontalScroll(rememberScrollState()).padding(12.dp)) {
                    Text(codigo, color = CTexto, fontFamily = FontFamily.Monospace, fontSize = 13.sp, lineHeight = 19.sp)
                }
            } else if (p.isNotBlank()) {
                Text(inline(p.trim('\n')), color = CTexto, fontSize = 16.sp, lineHeight = 25.sp,
                    fontFamily = FontFamily.Serif)
            }
        }
    }
}

private fun inline(t: String): AnnotatedString = buildAnnotatedString {
    t.lines().forEachIndexed { n, linha0 ->
        if (n > 0) append("\n")
        var linha = linha0
        if (linha.trimStart().startsWith("- ") || linha.trimStart().startsWith("* ")) {
            linha = "•  " + linha.trimStart().drop(2)
        }
        val h = Regex("^#{1,4} ").find(linha)
        if (h != null) {
            withStyle(SpanStyle(fontWeight = FontWeight.Bold)) { append(linha.drop(h.value.length)) }
            return@forEachIndexed
        }
        var i = 0
        while (i < linha.length) {
            when {
                linha.startsWith("**", i) && linha.indexOf("**", i + 2) > 0 -> {
                    val f = linha.indexOf("**", i + 2)
                    withStyle(SpanStyle(fontWeight = FontWeight.Bold)) { append(linha.substring(i + 2, f)) }
                    i = f + 2
                }
                linha[i] == '`' && linha.indexOf('`', i + 1) > 0 -> {
                    val f = linha.indexOf('`', i + 1)
                    withStyle(SpanStyle(fontFamily = FontFamily.Monospace, background = CCodigo, fontSize = 14.sp)) {
                        append(linha.substring(i + 1, f))
                    }
                    i = f + 1
                }
                else -> { append(linha[i]); i++ }
            }
        }
    }
}
