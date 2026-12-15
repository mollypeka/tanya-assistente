"""Roteamento de modelo: perguntas simples vão para o rápido, tarefas pesadas ficam no principal."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cerebro import nucleo  # noqa: E402


class Cliente:
    def __init__(self):
        self.modelos = []
        self.beta = SimpleNamespace(messages=self)

    def create(self, **kw):
        self.modelos.append(kw["model"])
        return SimpleNamespace(content=[SimpleNamespace(type="text", text="ok")], stop_reason="end_turn")


def _msg(texto):
    return [{"role": "user", "content": [{"type": "text", "text": "registros"},
                                         {"type": "text", "text": texto}]}]


@pytest.mark.parametrize("texto, simples", [
    ("oi, tudo bem?", True),
    ("que horas são?", True),
    ("me explica como funciona um índice", False),
    ("escreve um script em python pra ler um csv", False),
    ("qual a diferença entre sql e nosql?", False),
    ("x" * 200, False),
    ("linha um\nlinha dois", False),
])
def test_e_simples(texto, simples):
    assert nucleo.e_simples(texto) is simples


def test_roteia_so_quando_ninguem_escolheu(monkeypatch):
    monkeypatch.setattr(nucleo, "MODELO_RAPIDO", "claude-haiku-5-5")
    cliente = Cliente()
    m = nucleo.ModeloClaude(cliente=cliente, modelo="claude-opus-5-5", pesquisa=False)
    m("sistema", _msg("oi, tudo bem?"))
    m("sistema", _msg("me explica como funciona um índice"))
    m("sistema", _msg("oi de novo"), modelo="claude-sonnet-5-5")  # escolha do painel vence
    assert cliente.modelos == ["claude-haiku-5-5", "claude-opus-5-5", "claude-sonnet-5-5"]


def test_gemini_monta_o_pedido_e_le_a_resposta():
    pedidos = []

    def enviar(pedido):
        pedidos.append(pedido)
        return {"candidates": [{"content": {"parts": [{"text": "Índice acelera a busca."}]}}]}

    g = nucleo.ModeloGemini(chave="chave-de-teste", enviar=enviar)
    msgs = [{"role": "user", "content": [{"type": "text", "text": "registros"},
                                         {"type": "text", "text": "o que é índice?"}]},
            {"role": "assistant", "content": "oi"}]
    # o painel pode mandar um nome do Claude: o Gemini ignora e usa o próprio modelo
    assert g("sistema", msgs, modelo="claude-opus-5-5") == "Índice acelera a busca."
    assert "gemini-3.5-flash" in pedidos[0].full_url
    assert pedidos[0].get_header("X-goog-api-key") == "chave-de-teste"
    # pergunta pesada vai para o Pro
    g("sistema", [{"role": "user", "content": "me explica como funciona replicação de banco"}])
    assert "gemini-pro-latest" in pedidos[1].full_url


def test_gemini_pro_recusado_volta_para_o_flash():
    import io
    import urllib.error

    urls = []

    def enviar(pedido):
        urls.append(pedido.full_url)
        if "pro" in pedido.full_url:
            raise urllib.error.HTTPError(pedido.full_url, 429, "cota", {}, io.BytesIO())
        return {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}

    g = nucleo.ModeloGemini(chave="k", enviar=enviar)
    assert g("s", [{"role": "user", "content": "me explica como funciona replicação"}]) == "ok"
    assert ["pro-latest" in urls[0], "3.5-flash" in urls[1]] == [True, True]


def test_gemini_sem_chave_avisa():
    g = nucleo.ModeloGemini(chave="", enviar=lambda p: {})
    with pytest.raises(nucleo.FalhaClaude, match="GEMINI_API_KEY"):
        g("s", [{"role": "user", "content": "oi"}])


def test_desligado_vai_tudo_para_o_principal(monkeypatch):
    monkeypatch.setattr(nucleo, "MODELO_RAPIDO", "0")
    cliente = Cliente()
    m = nucleo.ModeloClaude(cliente=cliente, modelo="claude-opus-5-5", pesquisa=False)
    m("sistema", _msg("oi, tudo bem?"))
    assert cliente.modelos == ["claude-opus-5-5"]
