"""Teste com a Voyage de verdade (gasta poucos tokens). Só roda com VOYAGE_API_KEY."""

import os

import pytest

from cerebro import db, embeddings, memorias

pytestmark = pytest.mark.skipif(not os.getenv("VOYAGE_API_KEY"), reason="sem VOYAGE_API_KEY")


def test_acha_por_significado_sem_palavra_em_comum(url, ana):
    g = embeddings.Voyage()
    with db.como_usuario(ana, url) as c:
        certa, _ = memorias.criar(c, "Meu cachorro se chama Biscoito", "fato_usuario", "teste")
        memorias.criar(c, "A reunião do orçamento é na sexta", "fato_usuario", "teste")
    embeddings.indexar(ana, g, url)
    pergunta = g(["Qual é o nome do meu animal de estimação?"], "query")[0]
    estranha = g(["Qual a distância até Júpiter?"], "query")[0]
    with db.como_usuario(ana, url) as c:
        todas = embeddings.buscar(c, pergunta, g.modelo, minimo=-1)["memorias"]
        print("similaridades:", [(m["conteudo"], round(m["similaridade"], 3)) for m in todas])
        assert todas[0]["id"] == certa
        # o limite padrão precisa separar o que é lembrança do que não é
        assert embeddings.buscar(c, pergunta, g.modelo)["memorias"][0]["id"] == certa
        assert embeddings.buscar(c, estranha, g.modelo)["memorias"] == []
