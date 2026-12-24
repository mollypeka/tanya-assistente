package com.mollypeka.tanya.device.agent

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class LogicaTest {

    @Test
    fun extraiJsonComTextoEmVolta() {
        val o = Texto.extrairJson("Claro! ```json\n{\"tipo\": \"ui_click\", \"alvo\": \"Enviar {agora}\"}\n``` pronto")
        assertNotNull(o)
        assertEquals("ui_click", o!!.getString("tipo"))
        assertEquals("Enviar {agora}", o.getString("alvo"))
    }

    @Test
    fun jsonInvalidoDevolveNull() {
        assertNull(Texto.extrairJson("sem json aqui"))
    }

    @Test
    fun enviarSemprePedeConfirmacao() {
        assertNotNull(Seguranca.motivoConfirmacao(Acao("send_whatsapp", "João", "oi"), "com.whatsapp"))
        assertNotNull(Seguranca.motivoConfirmacao(Acao("ui_click", "Enviar"), "com.whatsapp"))
        assertNotNull(Seguranca.motivoConfirmacao(Acao("ui_click", "Finalizar pedido"), "com.android.chrome"))
        assertNotNull(Seguranca.motivoConfirmacao(Acao("ui_click", "Excluir"), "com.google.android.apps.photos"))
        assertNotNull(Seguranca.motivoConfirmacao(Acao("ui_click", "Pesquisar"), "com.nu.production"))
    }

    @Test
    fun acoesComunsNaoPedemConfirmacao() {
        assertNull(Seguranca.motivoConfirmacao(Acao("ui_click", "Pesquisar"), "com.pinterest"))
        assertNull(Seguranca.motivoConfirmacao(Acao("open_app", "YouTube"), "com.sec.android.app.launcher"))
        assertNull(Seguranca.motivoConfirmacao(Acao("ui_click", "Reenviar código"), "com.pinterest")) // "enviar" só como palavra inteira
    }

    @Test
    fun recusaSenhaEPermissoes() {
        assertNotNull(Seguranca.motivoRecusa(Acao("ui_type", "senha", "1234"), "com.app", temCampoSenha = true))
        assertNotNull(Seguranca.motivoRecusa(Acao("ui_click", "Permitir"), "com.google.android.permissioncontroller", false))
        assertNull(Seguranca.motivoRecusa(Acao("ui_type", "busca", "naruto"), "com.pinterest", false))
    }

    @Test
    fun guardaParaRepeticao() {
        val g = GuardaRepeticao()
        val a = Acao("ui_click", "Salvar")
        assertNull(g.registrar(a, telaMudou = false))
        assertNull(g.registrar(a, telaMudou = false))
        assertNotNull(g.registrar(a, telaMudou = false))
    }

    @Test
    fun guardaParaTelaParada() {
        val g = GuardaRepeticao()
        assertNull(g.registrar(Acao("ui_click", "A"), false))
        assertNull(g.registrar(Acao("ui_click", "B"), false))
        assertNull(g.registrar(Acao("ui_click", "C"), false))
        assertNotNull(g.registrar(Acao("ui_click", "D"), false))
    }

    @Test
    fun achaHabilidadeParecida() {
        val alto = Texto.parecido("troca meu papel de parede", "trocar o papel de parede da tela")
        val baixo = Texto.parecido("troca meu papel de parede", "mandar mensagem no whatsapp")
        assertTrue(alto > baixo)
    }

    @Test
    fun acaoIdaEVolta() {
        val lista = listOf(Acao("open_app", "Pinterest"), Acao("ui_type", "Pesquisar", "naruto"))
        assertEquals(lista, Acao.lista(Acao.listaJson(lista)))
    }
}
