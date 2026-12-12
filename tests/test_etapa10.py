"""O painel pela API de verdade em 127.0.0.1, com o PostgreSQL de verdade."""

import base64
import json
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import pytest

from cerebro import api, contas, db, memorias, nucleo
from conftest import SENHA


class Modelo:
    def __init__(self):
        self.escolhas = []

    def __call__(self, sistema, mensagens, modelo=None):
        self.escolhas.append(modelo)
        return "Certo."


def organizador(texto, registros):
    return {"itens": [{"titulo": "Turno", "conteudo": "O turno começa às sete",
                       "trecho": "o turno começa às sete", "conceitos": []}],
            "relacoes": [], "duvidas": []}


@pytest.fixture
def painel(url):
    fundo = ThreadPoolExecutor(max_workers=1)
    modelo = Modelo()
    app = api.Aplicacao(nucleo.Servicos(modelo), url, fundo, organizador=organizador)
    servidor = api.criar_servidor(app, 0)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{servidor.server_port}"

    def pedir(caminho, corpo=None, token=None):
        cab = {"Content-Type": "application/json"}
        if token:
            cab["Authorization"] = f"Bearer {token}"
        dados = None if corpo is None else json.dumps(corpo).encode()
        try:
            with urllib.request.urlopen(urllib.request.Request(base + caminho, dados, cab), timeout=30) as r:
                corpo_ = r.read()
                return r.status, json.loads(corpo_) if "json" in r.headers["Content-Type"] else corpo_, r.headers
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read()), e.headers

    pedir.modelo = modelo
    yield pedir
    servidor.shutdown()
    servidor.server_close()
    fundo.shutdown()


@pytest.fixture
def token_ana(url, ana):
    return contas.entrar("ana", SENHA, url=url)


def test_pagina_e_protecoes(painel):
    for caminho, trecho in (("/", b"CREBRO"), ("/painel.js", b"textContent"), ("/painel.css", b"cartao")):
        codigo, corpo, cab = painel(caminho)
        assert codigo == 200 and trecho[1:] in corpo
        assert "default-src 'self'" in cab["Content-Security-Policy"] and cab["X-Frame-Options"] == "DENY"
    assert painel("/../api.py")[0] == 404
    for caminho in ("/api/resumo", "/api/memorias", "/api/exportar", "/api/config"):
        assert painel(caminho)[0] == 401


def test_memorias_ver_editar_apagar_e_isolamento(painel, token_ana, url, ana, bia):
    with db.como_usuario(ana, url) as c:
        mid = str(memorias.criar(c, "<img src=x onerror=alert(1)> gosta de café", "preferencia", "teste")[0])
    token_bia = contas.entrar("bia", SENHA, url=url)
    assert painel("/api/resumo", token=token_ana)[1]["contagens"]["memorias"] == 1
    assert painel("/api/memorias?texto=caf%C3%A9", token=token_ana)[1][0]["id"] == mid
    assert painel("/api/memorias", token=token_bia)[1] == []
    assert painel("/api/memoria", {"id": mid, "conteudo": "x"}, token_bia)[0] == 400
    assert painel("/api/apagar", {"tipo": "memorias", "id": mid}, token_bia)[0] == 400
    assert painel("/api/apagar", {"tipo": "usuarios", "id": mid}, token_ana)[0] == 400
    assert painel("/api/memoria", {"id": mid, "conteudo": "gosta de chá", "importancia": 5}, token_ana)[0] == 200
    assert painel("/api/memorias", token=token_ana)[1][0]["conteudo"] == "gosta de chá"
    assert painel("/api/apagar", {"tipo": "memorias", "id": mid}, token_ana)[0] == 200
    assert painel("/api/memorias", token=token_ana)[1] == []


def test_todas_as_listas_respondem(painel, token_ana):
    from cerebro.painel import LISTAS
    for tipo in LISTAS:
        assert painel(f"/api/lista?tipo={tipo}", token=token_ana)[:2] == (200, [])
    assert painel("/api/lista?tipo=tokens", token=token_ana)[0] == 400


def test_documento_ensino_e_manutencao(painel, token_ana):
    arquivo = base64.b64encode("manual: ligar pela chave azul".encode()).decode()
    assert painel("/api/documento", {"nome": "manual.txt", "base64": arquivo}, token_ana)[1] == {"novo": True}
    assert painel("/api/documento", {"nome": "x.exe", "base64": base64.b64encode(b"outro conteudo").decode()}, token_ana)[0] == 400
    assert painel("/api/ensinar", {"texto": "Anote: o turno começa às sete"}, token_ana)[0] == 200
    rascunho = painel("/api/lista?tipo=ensinos", token=token_ana)[1][0]
    assert painel("/api/lista?tipo=conhecimentos", token=token_ana)[1] == []
    assert painel("/api/ensino", {"id": rascunho["id"], "aceitar": True}, token_ana)[0] == 200
    assert painel("/api/lista?tipo=conhecimentos", token=token_ana)[1][0]["titulo"] == "Turno"
    assert painel("/api/manutencao", {}, token_ana)[0] == 200
    assert painel("/api/lista?tipo=execucoes", token=token_ana)[1]


def test_configuracoes_valem_na_conversa(painel, token_ana):
    for ruim in ({"limite_claude_dia": -1}, {"guardar_memorias": "sim"},
                 {"modelo_conversa": "outro"}, {"usuario_id": "x"}):
        assert painel("/api/config", ruim, token_ana)[0] == 400
    assert painel("/api/config", {"guardar_memorias": False, "modelo_conversa": "claude-sonnet-5-5"},
                  token_ana)[0] == 200
    assert painel("/conversar", {"fala": "não anote isto"}, token_ana)[0] == 200
    assert painel.modelo.escolhas == ["claude-sonnet-5-5"]
    assert painel("/api/resumo", token=token_ana)[1]["contagens"]["mensagens"] == 0


def test_exportar_apagar_dados_e_sair(painel, token_ana, url, ana):
    assert painel("/conversar", {"fala": "meu segredo de teste"}, token_ana)[0] == 200
    exportado = painel("/api/exportar", token=token_ana)[1]
    assert "meu segredo de teste" in json.dumps(exportado, ensure_ascii=False)
    assert "senha_hash" not in json.dumps(exportado)
    assert painel("/api/apagar-dados", {"senha": "errada"}, token_ana)[0] == 400
    assert painel("/api/apagar-dados", {"senha": SENHA}, token_ana)[0] == 200
    depois = painel("/api/exportar", token=token_ana)[1]
    assert "meu segredo de teste" not in json.dumps(depois, ensure_ascii=False)
    assert depois["uso_api"]  # o registro de gasto permanece
    assert painel("/sair", {}, token_ana)[0] == 200
    assert painel("/api/resumo", token=token_ana)[0] == 401


def test_apagar_conta(painel, token_ana):
    assert painel("/api/apagar-conta", {"senha": SENHA}, token_ana)[0] == 200
    assert painel("/api/resumo", token=token_ana)[0] == 401
