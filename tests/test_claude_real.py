"""Teste com o Claude de verdade (gasta créditos). Só roda se pedido:
ANTHROPIC_API_KEY definida, ou TANYA_TESTAR_CLAUDE=1 depois de `ant auth login`."""

import os

import pytest

from cerebro import extrator, resumidor

pytestmark = pytest.mark.skipif(
    not (os.getenv("ANTHROPIC_API_KEY") or os.getenv("TANYA_TESTAR_CLAUDE") == "1"),
    reason="sem credencial da Anthropic")


def test_extrator_reconhece_correcao_e_ignora_pergunta():
    e = extrator.ExtratorClaude()
    registros = [{"id": "r1", "tipo": "memoria", "conteudo": "A reunião é na terça"}]
    itens = e("Você está errada, a reunião é na quinta.", [], registros)
    assert [(i["tipo"], i["alvo_id"], i["explicito"]) for i in itens] == [("correcao", "r1", True)]
    assert "quinta" in itens[0]["conteudo"].lower()
    assert e("Que horas são?", [], registros) == []


def test_nao_inventa_lembranca(url, ana):
    from cerebro import nucleo

    r = nucleo.responder(ana, "Qual é o nome do meu cachorro?",
                         nucleo.Servicos(nucleo.ModeloClaude(pesquisa=False)), url)
    print(r["resposta"])
    assert any(p in r["resposta"].lower() for p in ("não", "nao"))


def test_resumo_preserva_detalhes():
    r = resumidor.ResumidorClaude()(None, [
        {"papel": "usuario", "conteudo": "O servidor do CPD fica na sala 12."}])
    assert "12" in str(r)
