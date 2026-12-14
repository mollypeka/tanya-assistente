package com.mollypeka.tanya.device.messages

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.net.Uri
import android.os.Build
import android.provider.ContactsContract
import android.telephony.SmsManager
import com.mollypeka.tanya.device.access.TanyaAccessibility
import com.mollypeka.tanya.device.agent.Texto
import kotlinx.coroutines.delay
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withTimeoutOrNull
import kotlin.coroutines.resume

data class Contato(val nome: String, val numero: String)

/** Mensagens com envio VERIFICADO: só diz "enviada" quando o app ou o Android confirma. */
object Mensagens {

    fun acharContato(c: Context, quem: String): Contato? {
        val so = quem.filter { it.isDigit() || it == '+' }
        if (so.count { it.isDigit() } >= 8) return Contato(quem, so)
        val alvo = Texto.semAcento(quem.trim())
        return try {
            c.contentResolver.query(ContactsContract.CommonDataKinds.Phone.CONTENT_URI,
                arrayOf(ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME, ContactsContract.CommonDataKinds.Phone.NUMBER),
                null, null, null)?.use { cur ->
                var parcial: Contato? = null
                while (cur.moveToNext()) {
                    val nome = cur.getString(0) ?: continue
                    val num = cur.getString(1) ?: continue
                    val n = Texto.semAcento(nome)
                    if (n == alvo) return Contato(nome, num)
                    if (parcial == null && (n.startsWith(alvo) || n.contains(" $alvo"))) parcial = Contato(nome, num)
                }
                parcial
            }
        } catch (e: SecurityException) {
            null
        }
    }

    /** Número no formato internacional do Brasil (55 + DDD + número). */
    fun internacional(numero: String): String {
        var d = numero.filter { it.isDigit() }
        if (d.startsWith("0")) d = d.trimStart('0')
        if (d.length in 10..11) d = "55$d"
        return d
    }

    /** SMS: espera o resultado do envio do próprio Android. */
    suspend fun enviarSms(c: Context, numero: String, texto: String): Pair<Boolean, String> {
        val acao = "com.mollypeka.tanya.SMS_ENVIADO_${System.currentTimeMillis()}"
        val sms: SmsManager = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S)
            c.getSystemService(SmsManager::class.java) else @Suppress("DEPRECATION") SmsManager.getDefault()
        val partes = sms.divideMessage(texto)
        val resultado = withTimeoutOrNull(30_000) {
            suspendCancellableCoroutine<Int> { cont ->
                val rec = object : BroadcastReceiver() {
                    override fun onReceive(ctx: Context, intent: Intent) {
                        try { c.unregisterReceiver(this) } catch (_: Exception) {}
                        if (cont.isActive) cont.resume(resultCode)
                    }
                }
                if (Build.VERSION.SDK_INT >= 33) c.registerReceiver(rec, IntentFilter(acao), Context.RECEIVER_NOT_EXPORTED)
                else @Suppress("UnspecifiedRegisterReceiverFlag") c.registerReceiver(rec, IntentFilter(acao))
                val pi = PendingIntent.getBroadcast(c, 0, Intent(acao).setPackage(c.packageName),
                    PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_ONE_SHOT)
                try {
                    val enviados = ArrayList<PendingIntent>().apply { repeat(partes.size) { add(pi) } }
                    sms.sendMultipartTextMessage(numero, null, partes, enviados, null)
                } catch (e: Exception) {
                    try { c.unregisterReceiver(rec) } catch (_: Exception) {}
                    if (cont.isActive) cont.resume(-99)
                }
            }
        }
        return when (resultado) {
            android.app.Activity.RESULT_OK -> true to "SMS enviado e confirmado pelo Android."
            null -> false to "O Android não confirmou o envio do SMS em 30 segundos."
            -99 -> false to "Sem permissão para enviar SMS (ative em Ajustes > Permissões)."
            else -> false to "O SMS falhou (código $resultado)."
        }
    }

    /**
     * WhatsApp: abre a conversa com o texto pronto, toca em Enviar pela acessibilidade e
     * confere na tela que a mensagem apareceu na conversa e o campo ficou vazio.
     */
    suspend fun enviarWhatsapp(c: Context, numero: String, texto: String): Pair<Boolean, String> {
        val acc = TanyaAccessibility.atual ?: return false to "Ative o serviço de acessibilidade da Tanya."
        val pacote = listOf("com.whatsapp", "com.whatsapp.w4b").firstOrNull {
            try { c.packageManager.getPackageInfo(it, 0); true } catch (e: Exception) { false }
        } ?: return false to "WhatsApp não está instalado."
        val uri = Uri.parse("https://wa.me/${internacional(numero)}?text=" + Uri.encode(texto))
        c.startActivity(Intent(Intent.ACTION_VIEW, uri).setPackage(pacote).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        // espera a conversa abrir com o botão de enviar
        var botao: com.mollypeka.tanya.device.access.No? = null
        for (i in 0 until 20) {
            delay(500)
            val t = acc.tela()
            if (!t.pacote.startsWith("com.whatsapp")) continue
            botao = t.nos.firstOrNull { it.viewId.endsWith(":id/send") }
                ?: t.nos.firstOrNull { Texto.semAcento(it.desc) in setOf("enviar", "send") }
            if (botao != null) break
        }
        if (botao == null) return false to "A conversa abriu, mas não achei o botão Enviar (o número tem WhatsApp?)."
        if (!acc.clicar(botao)) return false to "Não consegui tocar em Enviar."
        // verificação
        val trecho = Texto.semAcento(texto.take(40))
        for (i in 0 until 12) {
            delay(500)
            val t = acc.tela()
            val campo = t.nos.firstOrNull { it.viewId.endsWith(":id/entry") || it.editavel }
            val campoVazio = campo == null || campo.texto.isBlank() || Texto.semAcento(campo.texto) != Texto.semAcento(texto)
            val naConversa = t.nos.any { !it.editavel && Texto.semAcento(it.texto).contains(trecho) }
            if (campoVazio && naConversa) return true to "Mensagem enviada no WhatsApp e confirmada na conversa."
        }
        return false to "Toquei em Enviar, mas não consegui confirmar que a mensagem saiu. Confira o WhatsApp."
    }
}
