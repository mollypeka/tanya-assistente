package com.mollypeka.tanya.device.access

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.graphics.Bitmap
import android.graphics.Path
import android.graphics.Rect
import android.os.Build
import android.os.Bundle
import android.view.Display
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import com.mollypeka.tanya.device.agent.Texto
import kotlinx.coroutines.delay
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withTimeoutOrNull
import java.io.ByteArrayOutputStream
import kotlin.coroutines.resume

/** Um elemento da tela, como a Tanya enxerga. */
data class No(
    val indice: Int,
    val texto: String,
    val desc: String,
    val viewId: String,
    val classe: String,
    val clicavel: Boolean,
    val editavel: Boolean,
    val rolavel: Boolean,
    val senha: Boolean,
    val limites: Rect,
    val info: AccessibilityNodeInfo,
) {
    fun rotulo(): String = texto.ifBlank { desc }.ifBlank { viewId.substringAfter(":id/") }
}

data class Tela(val pacote: String, val nos: List<No>) {
    val temSenha: Boolean get() = nos.any { it.senha }
    val assinatura: String get() = pacote + "|" + nos.joinToString(";") { it.rotulo().take(20) }.hashCode()

    /** Resumo compacto para a IA decidir o próximo passo. */
    fun resumo(max: Int = 140): String = buildString {
        append("App em primeiro plano: ").append(pacote).append('\n')
        nos.filter { it.texto.isNotBlank() || it.desc.isNotBlank() || it.clicavel || it.editavel || it.rolavel }
            .take(max).forEach { n ->
                append('[').append(n.indice).append("] ")
                append(n.classe.substringAfterLast('.'))
                if (n.texto.isNotBlank()) append(" \"").append(n.texto.take(80).replace('\n', ' ')).append('"')
                if (n.desc.isNotBlank()) append(" desc=\"").append(n.desc.take(60)).append('"')
                if (n.viewId.isNotBlank()) append(" id=").append(n.viewId.substringAfter(":id/"))
                val f = listOfNotNull(
                    "clicável".takeIf { n.clicavel }, "editável".takeIf { n.editavel },
                    "rolável".takeIf { n.rolavel }, "SENHA".takeIf { n.senha })
                if (f.isNotEmpty()) append(" (").append(f.joinToString(",")).append(')')
                append('\n')
            }
    }
}

class TanyaAccessibility : AccessibilityService() {

    @Volatile private var ultimoEvento = 0L
    @Volatile var pacoteAtual: String = ""
        private set

    override fun onServiceConnected() {
        atual = this
    }

    override fun onDestroy() {
        if (atual === this) atual = null
        super.onDestroy()
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        event ?: return
        ultimoEvento = System.currentTimeMillis()
        if (event.eventType == AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED) {
            event.packageName?.toString()?.let { if (it.isNotBlank()) pacoteAtual = it }
        }
    }

    override fun onInterrupt() {}

    // ---------------- ler a tela ----------------
    fun tela(): Tela {
        val raiz = rootInActiveWindow ?: return Tela(pacoteAtual, emptyList())
        val pacote = raiz.packageName?.toString() ?: pacoteAtual
        val lista = mutableListOf<No>()
        fun visitar(n: AccessibilityNodeInfo?, prof: Int) {
            if (n == null || prof > 40 || lista.size > 400) return
            if (n.isVisibleToUser) {
                val r = Rect().also { n.getBoundsInScreen(it) }
                lista.add(No(
                    indice = lista.size,
                    texto = n.text?.toString() ?: "",
                    desc = n.contentDescription?.toString() ?: "",
                    viewId = n.viewIdResourceName ?: "",
                    classe = n.className?.toString() ?: "",
                    clicavel = n.isClickable,
                    editavel = n.isEditable,
                    rolavel = n.isScrollable,
                    senha = n.isPassword,
                    limites = r,
                    info = n,
                ))
            }
            for (i in 0 until n.childCount) visitar(n.getChild(i), prof + 1)
        }
        visitar(raiz, 0)
        return Tela(pacote, lista)
    }

    /** Acha o elemento pelo índice ("[12]"), id, texto ou descrição. Prefere o que dá para clicar. */
    fun achar(tela: Tela, alvo: String, editavel: Boolean = false): No? {
        val a = alvo.trim()
        if (a.isEmpty()) return if (editavel) tela.nos.firstOrNull { it.editavel } else null
        Regex("^\\[?(\\d+)]?$").find(a)?.let { m -> return tela.nos.getOrNull(m.groupValues[1].toInt()) }
        val alvoN = Texto.semAcento(a)
        val candidatos = tela.nos.filter { !editavel || it.editavel }
        val exato = candidatos.filter {
            Texto.semAcento(it.texto) == alvoN || Texto.semAcento(it.desc) == alvoN ||
                it.viewId.endsWith(":id/$a") || it.viewId == a
        }
        val parcial = candidatos.filter {
            Texto.semAcento(it.texto).contains(alvoN) || Texto.semAcento(it.desc).contains(alvoN)
        }
        val achado = (exato.ifEmpty { parcial }).sortedByDescending { it.clicavel || it.editavel }.firstOrNull()
        return achado
    }

    private fun clicavelAcima(n: AccessibilityNodeInfo): AccessibilityNodeInfo? {
        var atual: AccessibilityNodeInfo? = n
        var passos = 0
        while (atual != null && passos < 8) {
            if (atual.isClickable) return atual
            atual = atual.parent
            passos++
        }
        return null
    }

    // ---------------- agir ----------------
    suspend fun clicar(no: No): Boolean {
        val alvo = clicavelAcima(no.info)
        if (alvo != null && alvo.performAction(AccessibilityNodeInfo.ACTION_CLICK)) return true
        return tocar(no.limites.centerX().toFloat(), no.limites.centerY().toFloat())
    }

    fun digitar(no: No, texto: String): Boolean {
        no.info.performAction(AccessibilityNodeInfo.ACTION_FOCUS)
        val args = Bundle().apply {
            putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, texto)
        }
        return no.info.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)
    }

    fun rolar(no: No?, paraFrente: Boolean, tela: Tela): Boolean {
        val alvo = no?.info ?: tela.nos.firstOrNull { it.rolavel }?.info ?: return false
        return alvo.performAction(
            if (paraFrente) AccessibilityNodeInfo.ACTION_SCROLL_FORWARD else AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD
        )
    }

    fun global(acao: String): Boolean = performGlobalAction(
        when (acao) {
            "back" -> GLOBAL_ACTION_BACK
            "home" -> GLOBAL_ACTION_HOME
            "recents" -> GLOBAL_ACTION_RECENTS
            "notifications" -> GLOBAL_ACTION_NOTIFICATIONS
            "quick_settings" -> GLOBAL_ACTION_QUICK_SETTINGS
            else -> GLOBAL_ACTION_BACK
        }
    )

    suspend fun tocar(x: Float, y: Float, duracao: Long = 60): Boolean {
        val caminho = Path().apply { moveTo(x, y) }
        return gesto(GestureDescription.Builder()
            .addStroke(GestureDescription.StrokeDescription(caminho, 0, duracao)).build())
    }

    suspend fun arrastar(x1: Float, y1: Float, x2: Float, y2: Float, duracao: Long = 350): Boolean {
        val caminho = Path().apply { moveTo(x1, y1); lineTo(x2, y2) }
        return gesto(GestureDescription.Builder()
            .addStroke(GestureDescription.StrokeDescription(caminho, 0, duracao)).build())
    }

    private suspend fun gesto(g: GestureDescription): Boolean = suspendCancellableCoroutine { cont ->
        val ok = dispatchGesture(g, object : GestureResultCallback() {
            override fun onCompleted(gestureDescription: GestureDescription?) {
                if (cont.isActive) cont.resume(true)
            }

            override fun onCancelled(gestureDescription: GestureDescription?) {
                if (cont.isActive) cont.resume(false)
            }
        }, null)
        if (!ok && cont.isActive) cont.resume(false)
    }

    /** Espera a tela parar de mudar (ou o tempo acabar). */
    suspend fun esperarCalmo(maxMs: Long = 4000, calmoMs: Long = 600) {
        val inicio = System.currentTimeMillis()
        delay(250)
        while (System.currentTimeMillis() - inicio < maxMs) {
            if (System.currentTimeMillis() - ultimoEvento > calmoMs) return
            delay(100)
        }
    }

    /** Captura da tela pelo serviço de acessibilidade (Android 11+), sem pedir de novo toda vez. */
    suspend fun printPng(): ByteArray? {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) return null
        return withTimeoutOrNull(5000) {
            suspendCancellableCoroutine { cont ->
                takeScreenshot(Display.DEFAULT_DISPLAY, mainExecutor, object : TakeScreenshotCallback {
                    override fun onSuccess(screenshot: ScreenshotResult) {
                        val bmp = Bitmap.wrapHardwareBuffer(screenshot.hardwareBuffer, screenshot.colorSpace)
                        val png = bmp?.copy(Bitmap.Config.ARGB_8888, false)?.let { reduzirPng(it) }
                        screenshot.hardwareBuffer.close()
                        if (cont.isActive) cont.resume(png)
                    }

                    override fun onFailure(errorCode: Int) {
                        if (cont.isActive) cont.resume(null)
                    }
                })
            }
        }
    }

    companion object {
        @Volatile
        var atual: TanyaAccessibility? = null
            private set

        fun reduzirPng(bmp: Bitmap, larguraMax: Int = 720): ByteArray {
            val escala = if (bmp.width > larguraMax) larguraMax.toFloat() / bmp.width else 1f
            val b = if (escala < 1f) Bitmap.createScaledBitmap(bmp, (bmp.width * escala).toInt(),
                (bmp.height * escala).toInt(), true) else bmp
            return ByteArrayOutputStream().also { b.compress(Bitmap.CompressFormat.PNG, 90, it) }.toByteArray()
        }
    }
}
