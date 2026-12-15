"""Cadeia de IAs: se uma falha, a próxima assume; o Claude, por último, vem com aviso."""

import io
import json
import sys
import urllib.error
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cerebro import nucleo  # noqa: E402


def falha(*a, **k):
    raise nucleo.FalhaClaude("sem cota")


def test_proxima_assume_quando_uma_falha():
    c = nucleo.ModeloEmCadeia([("gemini", falha), ("openrouter", lambda s, m: "resposta grátis")])
    assert c("s", [{"role": "user", "content": "oi"}]) == "resposta grátis"
    assert c.ultimo == "openrouter"


def test_claude_por_ultimo_avisa():
    c = nucleo.ModeloEmCadeia([("gemini", falha), ("openrouter", falha), ("claude", lambda s, m: "oi")])
    r = c("s", [{"role": "user", "content": "oi"}])
    assert r.startswith("(Aviso:") and r.endswith("oi") and "Claude" in r


def test_ninguem_responde():
    c = nucleo.ModeloEmCadeia([("gemini", falha), ("openrouter", lambda s, m: 1 / 0)])
    with pytest.raises(nucleo.FalhaClaude, match="Nenhuma IA respondeu"):
        c("s", [{"role": "user", "content": "oi"}])


def test_sem_chaves_fica_de_fora(monkeypatch):
    for k in ("GEMINI_API_KEY", "OPENROUTER_API_KEY", "ANTHROPIC_API_KEY", "TANYA_CADEIA"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    monkeypatch.setenv("OPENROUTER_API_KEY", "o")
    assert [n for n, _ in nucleo.cadeia_do_ambiente().elos] == ["gemini", "openrouter"]
    monkeypatch.delenv("GEMINI_API_KEY")
    monkeypatch.delenv("OPENROUTER_API_KEY")
    with pytest.raises(ValueError):
        nucleo.cadeia_do_ambiente()


def test_openrouter_usa_so_gratuitos_e_pula_o_que_falha():
    lista = {"data": [
        {"id": "pago/modelo", "context_length": 999999},
        {"id": "musica/x:free", "context_length": 500000, "architecture": {"output_modalities": ["audio"]}},
        {"id": "grande/a:free", "context_length": 200000},
        {"id": "pequeno/b:free", "context_length": 8000},
    ]}
    usados = []

    def enviar(pedido):
        if pedido.full_url.endswith("/models"):
            return lista
        nome = json.loads(pedido.data)["model"]
        usados.append(nome)
        assert pedido.get_header("Authorization") == "Bearer k"
        if nome == "grande/a:free":
            raise urllib.error.HTTPError(pedido.full_url, 429, "cota", {}, io.BytesIO())
        return {"choices": [{"message": {"content": "olá"}}]}

    o = nucleo.ModeloOpenRouter(chave="k", enviar=enviar)
    assert o.gratuitos() == ["grande/a:free", "pequeno/b:free"]
    assert o("s", [{"role": "user", "content": "oi"}]) == "olá"
    assert usados == ["grande/a:free", "pequeno/b:free"] and o.ultimo == "pequeno/b:free"
