"""Do assistente.py ao banco, passando pela API de verdade em 127.0.0.1.

Só o modelo (Claude) e o extrator são substituídos.
"""

import io
import json
import sys
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

from cerebro import api, contas, db, memorias, nucleo, orcamento
from cerebro.claude import FalhaClaude
from conftest import SENHA

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import assistente  # noqa: E402


class Modelo:
    def __init__(self, resposta="Entendido, Comandante."):
        self.resposta, self.pedidos = resposta, []

    def __call__(self, sistema, mensagens):
        self.pedidos.append((sistema, mensagens))
        return self.resposta


def contexto_de(pedido):
    return pedido[1][-1]["content"][0]["text"]


def test_nucleo_usa_memoria_e_grava_a_conversa(url, ana):
    modelo = Modelo()
    s = nucleo.Servicos(modelo)
    with db.como_usuario(ana, url) as c:
        memorias.criar(c, "Meu gato se chama Farofa", "fato_usuario", "teste")
    a = nucleo.responder(ana, "Qual o nome do meu gato?", s, url)
    b = nucleo.responder(ana, "E o que eu perguntei?", s, url, conversa_id=a["conversa_id"])
    assert a["conversa_id"] == b["conversa_id"]
    sistema, mensagens = modelo.pedidos[1]
    assert "Farofa" not in sistema and "Farofa" in contexto_de(modelo.pedidos[0])
    assert [m["role"] for m in mensagens] == ["user", "assistant", "user"]
    assert mensagens[0]["content"] == "Qual o nome do meu gato?"
    assert "Tanya Degurechaff" in sistema


def test_falha_do_modelo_ou_limite_nao_grava_nada(url, ana):
    def quebrado(s, m):
        raise FalhaClaude("sem rede")

    with pytest.raises(FalhaClaude):
        nucleo.responder(ana, "oi", nucleo.Servicos(quebrado), url)
    with db.como_usuario(ana, url) as c:
        c.execute("insert into configuracoes (limite_conversa_dia) values (0)")
    with pytest.raises(orcamento.LimiteAtingido):
        nucleo.responder(ana, "oi", nucleo.Servicos(Modelo()), url)
    with db.como_usuario(ana, url) as c:
        assert c.execute("select count(*) as n from mensagens").fetchone()["n"] == 0


def test_falha_no_segundo_plano_fica_registrada(url, ana):
    def extrator(*a):
        raise RuntimeError("quebrou")

    s = nucleo.Servicos(Modelo(), extrator=extrator)
    r = nucleo.responder(ana, "oi", s, url)
    nucleo.depois_de_responder(ana, "oi", r, s, url)
    with db.como_usuario(ana, url) as c:
        assert "quebrou" in c.execute("select erro from execucoes").fetchone()["erro"]


@pytest.fixture
def servidor_api(url, ana, tmp_path, monkeypatch):
    def extrator(fala, anteriores, registros):
        if "quinta" not in fala:
            return []
        return [{"tipo": "fato", "conteudo": "A prova é na quinta", "trecho": "a prova é na quinta",
                 "explicito": True, "alvo_id": None, "chave": None}]

    modelo = Modelo("**Anotado**, Comandante.")
    fundo = ThreadPoolExecutor(max_workers=1)
    app = api.Aplicacao(nucleo.Servicos(modelo, extrator=extrator), url, fundo)
    servidor = api.criar_servidor(app, 0)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    monkeypatch.setenv("TANYA_CEREBRO_URL", f"http://127.0.0.1:{servidor.server_port}")
    monkeypatch.setattr(assistente, "ARQ_TOKEN", tmp_path / "token")
    monkeypatch.setattr(assistente, "_conversa_id", None)
    yield SimpleNamespace(app=app, modelo=modelo, fundo=fundo, porta=servidor.server_port)
    servidor.shutdown()
    servidor.server_close()
    fundo.shutdown()


def test_assistente_fala_com_o_cerebro_e_lembra_depois(servidor_api, url, ana, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda *_: "ana")
    monkeypatch.setattr("getpass.getpass", lambda *_: SENHA)
    assert "ainda não entrou" in assistente.pensar("oi")
    assistente.entrar_no_cerebro()
    assert assistente.pensar("Anote: a prova é na quinta") == "Anotado, Comandante."
    servidor_api.fundo.submit(lambda: None).result()  # espera o aprendizado terminar
    monkeypatch.setattr(assistente, "_conversa_id", None)  # como se o aparelho reiniciasse
    assistente.pensar("Quando é a prova?")
    assert "[memória: fato_usuario" in contexto_de(servidor_api.modelo.pedidos[-1])


def pedir(porta, caminho, corpo=None, token=None, bruto=None):
    cab = {"Content-Type": "application/json"}
    if token:
        cab["Authorization"] = f"Bearer {token}"
    dados = bruto if bruto is not None else (json.dumps(corpo).encode() if corpo is not None else None)
    try:
        with urllib.request.urlopen(urllib.request.Request(
                f"http://127.0.0.1:{porta}{caminho}", dados, cab), timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_api_recusa_o_que_deve(servidor_api, url, ana):
    p = servidor_api.porta
    assert pedir(p, "/saude") == (200, {"ok": True})
    assert pedir(p, "/conversar", {"fala": "oi"})[0] == 401
    assert pedir(p, "/conversar", {"fala": "oi"}, "token-falso")[0] == 401
    token = contas.entrar("ana", SENHA, url=url)
    assert pedir(p, "/conversar", {"fala": ""}, token)[0] == 400
    assert pedir(p, "/conversar", {"fala": "x" * 4001}, token)[0] == 400
    assert pedir(p, "/conversar", {"fala": "oi", "conversa_id": "1; drop"}, token)[0] == 400
    assert pedir(p, "/conversar", token=token, bruto=b"{")[0] == 400
    assert pedir(p, "/outra")[0] == 404
    for _ in range(api.TENTATIVAS):
        assert pedir(p, "/entrar", {"nome": "ana", "senha": "errada"})[0] == 401
    assert pedir(p, "/entrar", {"nome": "ana", "senha": SENHA})[0] == 429


def test_conversa_de_outra_conta_nao_e_usada(url, ana, bia):
    s = nucleo.Servicos(Modelo())
    da_ana = nucleo.responder(ana, "segredo da Ana", s, url)["conversa_id"]
    r = nucleo.responder(bia, "oi", s, url, conversa_id=str(da_ana))
    assert r["conversa_id"] != da_ana
    assert "segredo" not in json.dumps(s.modelo.pedidos[-1][1], default=str)


def test_cliente_nao_manda_senha_sem_https(monkeypatch):
    monkeypatch.setenv("TANYA_CEREBRO_URL", "http://exemplo.com")
    with pytest.raises(ValueError):
        assistente._chamar_cerebro("/entrar", {})


def test_sem_cerebro_o_assistente_segue_como_antes(monkeypatch):
    monkeypatch.delenv("TANYA_CEREBRO_URL", raising=False)
    assert assistente.url_cerebro() == ""


def test_formato_do_pedido_ao_claude():
    respostas = [
        SimpleNamespace(stop_reason="pause_turn", content=[]),
        SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="pronto")])]
    pedidos = []

    def create(**kw):
        pedidos.append(kw)
        return respostas.pop(0)

    cliente = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    pergunta = "explica como funciona um índice"  # pesada: continua no Opus (perguntas curtas vão ao Haiku)
    assert nucleo.ModeloClaude(cliente, pesquisa=True)("s", [{"role": "user", "content": pergunta}]) == "pronto"
    assert pedidos[0]["model"] == "claude-opus-5-5"
    assert pedidos[0]["tools"][0]["type"] == "web_search_20260318"
    assert len(pedidos) == 2
