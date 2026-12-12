"""Regras de aprendizado no PostgreSQL de verdade.

As propostas são escritas à mão no lugar do Claude: testa o que o sistema FAZ com elas,
não se o modelo identifica bem (isso é test_claude_real.py).
"""

import json
from types import SimpleNamespace

from cerebro import aprendizado, contexto, curto_prazo, db, extrator, memorias


def item(tipo, conteudo, trecho, explicito=True, alvo_id=None, chave=None):
    return {"tipo": tipo, "conteudo": conteudo, "trecho": trecho, "explicito": explicito,
            "alvo_id": alvo_id, "chave": chave}


def ensinar(url, uid, fala, *itens):
    with db.como_usuario(uid, url) as c:
        cid = curto_prazo.abrir_conversa(c)
    return aprendizado.aprender_da_fala(uid, cid, fala, lambda *a: list(itens), url)


def ativas(c):
    return [m["conteudo"] for m in memorias.listar(c)]


def semente(url, uid, texto="A reunião é na terça"):
    with db.como_usuario(uid, url) as c:
        return str(memorias.criar(c, texto, "fato_usuario", "teste", confianca=0.9)[0])


def test_correcao_explicita_troca_e_guarda_o_historico(url, ana):
    antiga = semente(url, ana)
    fala = "Você está errada, a reunião é na quinta"
    assert ensinar(url, ana, fala, item("correcao", "A reunião é na quinta",
                                        "a reunião é na quinta", alvo_id=antiga)) == ["correcao_aplicada"]
    with db.como_usuario(ana, url) as c:
        assert ativas(c) == ["A reunião é na quinta"]
        assert memorias.obter(c, antiga)["estado"] == "desatualizada"
        assert [h["acao"] for h in memorias.historico(c, antiga)] == ["criada", "alterada"]
        cid = curto_prazo.abrir_conversa(c)  # outra sessão
        bloco = contexto.montar(c, cid, "Quando é a reunião?")["memoria"]
        assert "use a informação nova" in bloco and "antes: A reunião é na terça" in bloco


def test_informacao_duvidosa_nao_substitui_a_confiavel(url, ana):
    antiga = semente(url, ana)
    fala = "Acho que a reunião é na sexta"
    # mesmo que o modelo diga que foi explícito, a dúvida na fala vence
    assert ensinar(url, ana, fala, item("fato", "A reunião é na sexta", "a reunião é na sexta",
                                        alvo_id=antiga)) == ["correcao_pendente"]
    with db.como_usuario(ana, url) as c:
        assert ativas(c) == ["A reunião é na terça"]
        cid = curto_prazo.abrir_conversa(c)
        assert "pergunte antes de usar" in contexto.montar(c, cid, "Quando é a reunião?")["memoria"]
        pendente = c.execute("select id from correcoes where estado = 'pendente'").fetchone()["id"]
        assert aprendizado.resolver(c, pendente, True)
        assert ativas(c) == ["A reunião é na sexta"]
        assert aprendizado.resolver(c, pendente, True) is False


def test_rejeitar_mantem_a_original(url, ana, bia):
    antiga = semente(url, ana)
    ensinar(url, ana, "talvez seja sexta", item("correcao", "É sexta", "seja sexta", alvo_id=antiga))
    with db.como_usuario(ana, url) as c:
        pendente = c.execute("select id from correcoes").fetchone()["id"]
    with db.como_usuario(bia, url) as c:
        assert aprendizado.resolver(c, pendente, True) is False
    with db.como_usuario(ana, url) as c:
        assert aprendizado.resolver(c, pendente, False)
        assert ativas(c) == ["A reunião é na terça"]


def test_preferencia_vale_em_outra_sessao_e_deducao_nao_sobrescreve(url, ana):
    ensinar(url, ana, "Prefiro que fale de maneira descontraída",
            item("preferencia", "Falar de maneira descontraída", "maneira descontraída", chave="Tom"))
    assert ensinar(url, ana, "Bom dia, senhora",
                   item("preferencia", "Falar formalmente", "senhora", explicito=False,
                        chave="tom")) == ["preferencia_ignorada"]
    with db.como_usuario(ana, url) as c:
        cid = curto_prazo.abrir_conversa(c)
        bloco = contexto.montar(c, cid, "oi")["memoria"]
        assert "tom: Falar de maneira descontraída" in bloco and "formalmente" not in bloco


def test_nao_aprende_o_que_o_usuario_nao_disse_nem_segredos(url, ana):
    assert ensinar(url, ana, "Que horas são?",
                   item("fato", "Mora na Lua", "moro na Lua")) == ["sem_base_na_fala"]
    assert ensinar(url, ana, "Não precisa guardar, mas estou cansado",
                   item("fato", "Está cansado", "estou cansado")) == ["usuario_pediu_para_nao_guardar"]
    chamadas = []
    with db.como_usuario(ana, url) as c:
        cid = curto_prazo.abrir_conversa(c)
    r = aprendizado.aprender_da_fala(ana, cid, "minha senha é abc123", lambda *a: chamadas.append(a), url)
    assert r == ["segredo_recusado"] and chamadas == []
    with db.como_usuario(ana, url) as c:
        assert ativas(c) == []


def test_aprendizado_desligado(url, ana):
    with db.como_usuario(ana, url) as c:
        aprendizado.ligar(c, False)
    assert ensinar(url, ana, "moro aqui", item("fato", "Mora aqui", "moro aqui")) == ["aprendizado_desligado"]


def test_id_inventado_nao_atinge_outra_conta(url, ana, bia):
    da_ana = semente(url, ana)
    ensinar(url, bia, "a reunião é sábado",
            item("correcao", "A reunião é sábado", "a reunião é sábado", alvo_id=da_ana))
    with db.como_usuario(ana, url) as c:
        assert ativas(c) == ["A reunião é na terça"]


def test_apagar_memoria_apaga_correcoes_e_experiencias_dela(url, ana):
    antiga = semente(url, ana)
    ensinar(url, ana, "a reunião é quinta",
            item("correcao", "A reunião é quinta", "a reunião é quinta", alvo_id=antiga))
    with db.como_usuario(ana, url) as c:
        nova = memorias.listar(c)[0]["id"]
        assert memorias.apagar(c, nova)
        for tabela in ("correcoes", "experiencias"):
            assert c.execute(f"select count(*) as n from {tabela}").fetchone()["n"] == 0


def test_formato_do_pedido_do_extrator():
    pedidos = []

    def create(**kwargs):
        pedidos.append(kwargs)
        return SimpleNamespace(stop_reason="end_turn",
                               content=[SimpleNamespace(type="text", text='{"itens": []}')])

    cliente = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    assert extrator.ExtratorClaude(cliente)("oi", [], []) == []
    assert pedidos[0]["output_config"]["format"]["schema"] == extrator.ESQUEMA
    assert json.loads(pedidos[0]["messages"][0]["content"])["ultima_fala_do_usuario"] == "oi"
