"""Limite de uso, manutenção e reflexão no PostgreSQL de verdade.

O reflexor é substituído por respostas escritas à mão no lugar do Claude.
"""

import datetime as dt

import psycopg
import pytest

from cerebro import (aprendizado, curto_prazo, db, embeddings, manutencao, memorias, orcamento,
                     reflexao)


def configurar(c, **campos):
    c.execute("insert into configuracoes default values on conflict do nothing")
    for nome, valor in campos.items():
        c.execute(f"update configuracoes set {nome} = %s", (valor,))


def pendentes(c):
    return c.execute("select * from recomendacoes where estado = 'pendente' order by tipo").fetchall()


def test_limite_diario_vale_para_todos_os_pedidos(url, ana, bia):
    with db.como_usuario(ana, url) as c:
        configurar(c, limite_claude_dia=1, limite_voyage_dia=0)
        cid = curto_prazo.abrir_conversa(c)
        memorias.criar(c, "algo", "contexto", "teste")
    orcamento.reservar(ana, "claude", "teste", url)
    with pytest.raises(orcamento.LimiteAtingido):
        orcamento.reservar(ana, "claude", "teste", url)
    orcamento.reservar(bia, "claude", "teste", url)  # o limite é por conta
    chamadas = []
    assert aprendizado.aprender_da_fala(ana, cid, "moro aqui", lambda *a: chamadas.append(a), url) \
        == ["limite_de_uso_atingido"]

    class Gerador:
        modelo = "teste"

        def __call__(self, textos, tipo):
            chamadas.append(textos)

    assert embeddings.indexar(ana, Gerador(), url) == 0 and chamadas == []
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with db.como_usuario(ana, url) as c:
            c.execute("delete from uso_api")


def test_manutencao_sugere_sem_alterar_e_respeita_a_resposta(url, ana):
    ontem = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)
    with db.como_usuario(ana, url) as c:
        memorias.criar(c, "A reunião de sexta é importante!", "contexto", "teste")
        memorias.criar(c, "a reuniao de sexta e importante", "contexto", "teste")
        memorias.criar(c, "O curso começa na terça", "fato_usuario", "teste")
        memorias.criar(c, "O curso começa na quinta", "fato_usuario", "teste")
        memorias.criar(c, "lembrete vencido", "contexto", "teste", expira_em=ontem)
    r = manutencao.executar(ana, url)
    assert (r["vencidas"], r["duplicata"], r["conflito"]) == (1, 1, 1)
    assert manutencao.executar(ana, url) is None  # ainda não passou o intervalo
    assert manutencao.executar(ana, url, forcar=True)["duplicata"] == 0  # não repete
    with db.como_usuario(ana, url) as c:
        assert len(memorias.listar(c)) == 4  # nada foi mexido sozinho
        conflito, duplicata = pendentes(c)
        assert manutencao.responder(c, duplicata["id"], True)
        assert manutencao.responder(c, conflito["id"], False)
        assert len(memorias.listar(c)) == 3
    manutencao.executar(ana, url, forcar=True)
    with db.como_usuario(ana, url) as c:
        assert pendentes(c) == []
        assert c.execute("select count(*) as n from execucoes where erro is null").fetchone()["n"] == 3  # a fora de hora não conta


def test_manutencao_desligada_e_falha_registrada(url, ana, monkeypatch):
    with db.como_usuario(ana, url) as c:
        configurar(c, manutencao_ativa=False)
    assert manutencao.executar(ana, url) is None

    def quebrar(conn):
        raise RuntimeError("falha de teste")

    monkeypatch.setattr(manutencao, "revisar", quebrar)
    with pytest.raises(RuntimeError):
        manutencao.executar(ana, url, forcar=True)
    with db.como_usuario(ana, url) as c:
        assert "falha de teste" in c.execute("select erro from execucoes").fetchone()["erro"]


def test_reflexao_registra_e_so_sugere(url, ana):
    with db.como_usuario(ana, url) as c:
        velha, _ = memorias.criar(c, "Trabalha no turno da noite", "fato_usuario", "teste")
        cid = curto_prazo.abrir_conversa(c)
        for papel, texto in [("usuario", "Agora trabalho de manhã"), ("assistente", "Entendido"),
                             ("usuario", "Comecei a escala nova"), ("assistente", "Ótimo")]:
            curto_prazo.adicionar(c, cid, papel, texto)

    def reflexor(msgs, conhecidas):
        return {"aprendizados": ["mudou de turno"], "correcoes": [], "erros_da_assistente": [],
                "projetos_para_continuar": ["escala"], "preferencias_novas": [],
                "lembrar": [{"conteudo": "Começou a escala nova", "trecho": "Comecei a escala nova"},
                            {"conteudo": "Gosta de chá", "trecho": "adoro chá"}],
                "desatualizadas": [{"id": str(velha), "motivo": "agora é de manhã"},
                                   {"id": "inventado", "motivo": "x"}]}

    assert reflexao.refletir(ana, cid, reflexor, url)
    assert reflexao.refletir(ana, cid, reflexor, url) is None  # nada novo
    with db.como_usuario(ana, url) as c:
        assert [r["tipo"] for r in pendentes(c)] == ["desatualizada", "lembrar"]
        assert len(memorias.listar(c)) == 1
        assert c.execute("select count(*) as n from reflexoes").fetchone()["n"] == 1
        for r in pendentes(c):
            assert manutencao.responder(c, r["id"], True)
        assert [m["conteudo"] for m in memorias.listar(c)] == ["Começou a escala nova"]


def test_reflexao_desligada(url, ana):
    with db.como_usuario(ana, url) as c:
        configurar(c, reflexao_ativa=False)
        cid = curto_prazo.abrir_conversa(c)
    assert reflexao.refletir(ana, cid, lambda *a: pytest.fail("não devia chamar"), url) is None
