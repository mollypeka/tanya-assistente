"""A janela: só entra quem tem o código, e o editor não sai da Oficina."""
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "interface"))
import os

antes = os.environ.get("TANYA_MOTOR")
import app  # noqa: E402

if antes is None:
    os.environ.pop("TANYA_MOTOR", None)  # importar a janela não muda os outros testes


def test_nome_de_arquivo_fora_da_oficina_e_recusado():
    for nome in ["../x.py", "a/b.py", "..", ".env", "", "c:\\x"]:
        with pytest.raises(ValueError):
            app.arquivo(nome)
    assert app.arquivo("main.py").parent == app.OFICINA


def test_posso_espera_o_clique():
    resultado = []
    t = threading.Thread(target=lambda: resultado.append(app.perguntar("Posso?")))
    t.start()
    while app.estado["pergunta"] is None:
        pass
    app.acao_da_tela("/api/responder", {"sim": True})
    t.join(5)
    assert resultado == [True]
    assert app.estado["pergunta"] is None


def test_sem_codigo_nao_entra():
    import urllib.error
    import urllib.request

    s = app.ThreadingHTTPServer(("127.0.0.1", 0), app.Servidor)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{s.server_address[1]}/api/terminal"
    try:
        with pytest.raises(urllib.error.HTTPError) as erro:
            urllib.request.urlopen(urllib.request.Request(url, data=b'{"comando":"whoami"}', method="POST"))
        assert erro.value.code == 403
    finally:
        s.shutdown()


def test_rosto_segue_a_resposta():
    assert app.rosto_para("Deu certo, os testes passaram!") == "orgulhosa"
    assert app.rosto_para("kkkk boa") == "rindo"
    assert app.rosto_para("Tá.") == "feliz"


def test_automacao_roda_na_hora(monkeypatch, tmp_path):
    monkeypatch.setattr(app, "OFICINA", tmp_path)
    monkeypatch.setattr(app, "pedidos", app.queue.Queue())
    lista = app.acao_da_tela("/api/automacoes", {"pedido": "me lembra da água", "minutos": 30})["automacoes"]
    assert lista[0]["minutos"] == 30
    app.rodar_automacoes(lista[0]["proxima"] - 1)
    assert app.pedidos.empty()
    app.rodar_automacoes(lista[0]["proxima"] + 1)
    assert app.pedidos.get_nowait() == "me lembra da água"
    assert app.acao_da_tela("/api/arquivos", {}) == {"arquivos": []}
    assert app.acao_da_tela("/api/automacoes", {"apagar": 0}) == {"automacoes": []}
