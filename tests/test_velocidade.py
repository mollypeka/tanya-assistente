import assistente


class Tags:
    def json(self):
        return {"models": [{"name": "tanya:latest"}, {"name": "tanya:4b"}]}


def test_voz_usa_o_cerebro_que_cabe_na_placa(monkeypatch):
    monkeypatch.setattr(assistente, "MODELO_DE_VOZ", "tanya:4b")
    monkeypatch.delenv("TANYA_MODELO", raising=False)
    buscar = lambda *a, **k: Tags()
    assert assistente.modelo_para_conversar(False, buscar) == "tanya:4b"
    assert assistente.modelo_para_conversar(True, buscar) == assistente.LOCAL_MODELO


def test_escolha_do_usuario_manda(monkeypatch):
    monkeypatch.setenv("TANYA_MODELO", "outro")
    assert assistente.modelo_para_conversar(False, lambda *a, **k: Tags()) == assistente.LOCAL_MODELO


def test_memoria_so_cresce_com_texto_grande(monkeypatch):
    monkeypatch.setattr(assistente, "_contexto_em_uso", 0)
    assert assistente.contexto_para([{"content": "oi"}]) == assistente.LOCAL_CONTEXTO
    assert assistente.contexto_para([{"content": "x" * 40000}]) == assistente.CONTEXTO_MAXIMO
    assert assistente.contexto_para([{"content": "oi"}]) == assistente.CONTEXTO_MAXIMO
