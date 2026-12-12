"""Mecânica da busca vetorial e dos conceitos, no PostgreSQL de verdade.

GeradorDeTeste NÃO entende significado (só conta palavras): serve para testar gravação,
isolamento e atualização. A qualidade semântica só é testada em test_voyage_real.py.
"""

import io
import json
import urllib.error

import pytest

from cerebro import conceitos, contexto, curto_prazo, db, embeddings, longo_prazo, memorias

PALAVRAS = ["java", "bolo", "carro"]


class GeradorDeTeste:
    modelo = "teste-contagem"

    def __init__(self):
        self.chamadas = []

    def __call__(self, textos, tipo):
        self.chamadas.append((tipo, list(textos)))
        saida = []
        for t in textos:
            v = [0.0] * 1024
            for i, p in enumerate(PALAVRAS):
                v[i] = float(t.lower().count(p))
            v[1023] = 0.01  # nunca um vetor nulo
            saida.append(v)
        return saida


def guardar(conn, titulo, texto):
    return conn.execute(
        "insert into conhecimentos (titulo, conteudo, categoria, fonte) values (%s, %s, 'nota', 'teste') "
        "returning id", (titulo, texto)).fetchone()["id"]


def vetores(conn):
    return conn.execute("select count(*) as n from embeddings").fetchone()["n"]


def test_indexar_so_o_que_falta_e_refazer_quando_o_texto_muda(url, ana):
    g = GeradorDeTeste()
    with db.como_usuario(ana, url) as c:
        mid, _ = memorias.criar(c, "estudo java", "assunto", "teste")
        guardar(c, "Receita", "bolo de cenoura")
    assert embeddings.indexar(ana, g, url) == 2
    assert embeddings.indexar(ana, g, url) == 0 and len(g.chamadas) == 1
    with db.como_usuario(ana, url) as c:
        memorias.atualizar(c, mid, importancia=5)
        assert vetores(c) == 2
        memorias.atualizar(c, mid, conteudo="agora estudo carro")
        assert vetores(c) == 1
    assert embeddings.indexar(ana, g, url) == 1


def test_limite_de_lotes(url, ana):
    with db.como_usuario(ana, url) as c:
        for i in range(5):
            memorias.criar(c, f"item {i}", "contexto", "teste")
    assert embeddings.indexar(ana, GeradorDeTeste(), url, lote=2, max_lotes=1) == 2


def test_texto_alterado_durante_o_envio_nao_recebe_vetor_velho(url, ana):
    with db.como_usuario(ana, url) as c:
        mid, _ = memorias.criar(c, "java", "assunto", "teste")

    class AlteraNoMeio(GeradorDeTeste):
        def __call__(self, textos, tipo):
            with db.como_usuario(ana, url) as c:
                memorias.atualizar(c, mid, conteudo="bolo")
            return super().__call__(textos, tipo)

    assert embeddings.indexar(ana, AlteraNoMeio(), url, max_lotes=1) == 0


def test_busca_ordena_filtra_e_isola_contas(url, ana, bia):
    g = GeradorDeTeste()
    with db.como_usuario(ana, url) as c:
        certo, _ = memorias.criar(c, "java java", "assunto", "teste")
        memorias.criar(c, "bolo", "assunto", "teste")
        velho, _ = memorias.criar(c, "java antigo", "assunto", "teste")
    with db.como_usuario(bia, url) as c:
        for i in range(60):  # muitos vetores de outra conta, iguais ao da pergunta
            memorias.criar(c, f"java java {i}", "assunto", "teste")
    embeddings.indexar(ana, g, url)
    embeddings.indexar(bia, g, url)
    pergunta = g(["java"], "query")[0]
    with db.como_usuario(ana, url) as c:
        memorias.atualizar(c, velho, estado="arquivada")
        achadas = embeddings.buscar(c, pergunta, g.modelo)["memorias"]
        assert [m["id"] for m in achadas] == [certo]
        assert embeddings.buscar(c, pergunta, "outro-modelo")["memorias"] == []
        r = longo_prazo.lembrar(c, "xyz", vetor=pergunta, modelo=g.modelo)
        assert [m["id"] for m in r["memorias"]] == [certo] and r["encontrou"]


def test_falha_da_busca_por_significado_e_avisada(url, ana):
    class Quebrado:
        modelo = "teste"

        def __call__(self, textos, tipo):
            raise embeddings.FalhaEmbeddings("Voyage: sem conexão.")

    with db.como_usuario(ana, url) as c:
        cid = curto_prazo.abrir_conversa(c)
        memorias.criar(c, "gosta de java", "assunto", "teste")
    r = contexto.montar_para(ana, cid, "java", Quebrado(), url)
    assert r["busca_por_significado"] is False and r["falha_na_busca"] and r["encontrou"]


def test_conceitos_trazem_conhecimento_relacionado(url, ana, bia):
    with db.como_usuario(ana, url) as c:
        k = guardar(c, "Spring", "O Spring Boot sobe um servidor embutido")
        conceitos.vincular(c, k, "Spring Boot")
        conceitos.relacionar(c, "Java", "Spring Boot")
        assert conceitos.criar(c, "JAVA") == conceitos.criar(c, "java")
        r = longo_prazo.lembrar(c, "O que você sabe de Java?")
        assert [x["id"] for x in r["conhecimentos"]] == [k]
        assert conceitos.citados(c, "javascript") == []
    with db.como_usuario(bia, url) as c:
        assert longo_prazo.lembrar(c, "O que você sabe de Java?")["encontrou"] is False


def test_formato_do_pedido_a_voyage_e_erros():
    pedidos = []

    def enviar(pedido):
        pedidos.append(pedido)
        return json.dumps({"data": [{"index": 0, "embedding": [0.5] * 1024}]}).encode()

    g = embeddings.Voyage("chave-de-teste", enviar=enviar)
    assert len(g(["oi"], "query")[0]) == 1024
    assert pedidos[0].full_url == "https://api.voyageai.com/v1/embeddings"
    assert pedidos[0].get_header("Authorization") == "Bearer chave-de-teste"
    assert json.loads(pedidos[0].data) == {
        "input": ["oi"], "model": "voyage-4", "input_type": "query", "output_dimension": 1024}

    def recusar(pedido):
        raise urllib.error.HTTPError(pedido.full_url, 401, "no", {}, io.BytesIO())

    with pytest.raises(embeddings.FalhaEmbeddings, match="chave recusada"):
        embeddings.Voyage("x", enviar=recusar)(["oi"], "query")


def test_sem_chave(monkeypatch):
    monkeypatch.delenv("VOYAGE_API_KEY", raising=False)
    with pytest.raises(embeddings.FalhaEmbeddings):
        embeddings.Voyage()
