"""Tanya própria: pensa, ouve e fala sem nenhuma IA de fora."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import assistente  # noqa: E402


@pytest.fixture(autouse=True)
def modo_proprio(monkeypatch):
    monkeypatch.delenv("TANYA_NUVEM", raising=False)
    monkeypatch.delenv("TANYA_VOZ_FISH", raising=False)
    # mesmo com chaves de nuvem no ambiente, nenhuma delas pode ser usada
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    monkeypatch.setenv("OPENROUTER_API_KEY", "o")
    monkeypatch.setenv("FISH_API_KEY", "f")
    monkeypatch.setenv("FISH_VOICE_ID", "abcdefghij1234")
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    monkeypatch.setenv("TANYA_CEREBRO_URL", "https://exemplo.com")
    assistente.historico_compat.clear()


class Resposta:
    def __init__(self, status=200, dados=None, texto=""):
        self.status_code, self._dados, self.text = status, dados, texto

    def json(self):
        return self._dados


def test_padrao_e_so_o_cerebro_proprio():
    assert assistente.so_local()
    assert [n for n, _ in assistente.cerebros()] == ["cérebro próprio"]
    assert assistente.url_cerebro() == ""  # o servidor (que usa IAs da nuvem) fica desligado


def test_nuvem_so_com_pedido_explicito(monkeypatch):
    monkeypatch.setenv("TANYA_NUVEM", "1")
    assert not assistente.so_local()
    assert [n for n, _ in assistente.cerebros()] == ["Gemini", "outra IA"]


def test_na_voz_pergunta_curta_vai_rapida_sem_raciocinio(monkeypatch):
    monkeypatch.setattr(assistente, "MODO_TEXTO", False)  # modo voz
    pedidos = []

    def enviar(url, json, timeout):
        pedidos.append((url, json))
        return Resposta(dados={"message": {"role": "assistant", "content": "Oi, Comandante."}})

    msgs = [{"role": "user", "content": "oi"}]
    assert assistente.pedir_local(msgs, enviar=enviar) == "Oi, Comandante."
    url, corpo = pedidos[0]
    assert url == "http://127.0.0.1:11434/api/chat"
    # voz + pedido curto: rápido, sem raciocínio escondido, resposta curta
    assert corpo["model"] == "tanya" and corpo["think"] is False and corpo["messages"] == msgs
    assert corpo["options"]["num_predict"] == 768


def test_no_texto_ou_pedido_grande_responde_completo(monkeypatch):
    monkeypatch.delenv("TANYA_RACIOCINIO", raising=False)
    monkeypatch.setattr(assistente, "MODO_TEXTO", True)  # modo texto
    enviado = {}

    def enviar(url, json, timeout):
        enviado.update(json)
        return Resposta(dados={"message": {"role": "assistant", "content": "ok"}})

    # texto: resposta completa, mas sem raciocínio escondido (padrão)
    assistente.pedir_local([{"role": "user", "content": "me explica bem isso"}], enviar=enviar)
    assert enviado["think"] is False and enviado["options"]["num_predict"] == 2048

    # mesmo na voz, um texto grande colado pede resposta completa
    monkeypatch.setattr(assistente, "MODO_TEXTO", False)
    enviado.clear()
    assistente.pedir_local([{"role": "user", "content": "x" * 2000}], enviar=enviar)
    assert enviado["options"]["num_predict"] == 2048


def test_raciocinio_escondido_e_opcional(monkeypatch):
    monkeypatch.setenv("TANYA_RACIOCINIO", "1")
    monkeypatch.setattr(assistente, "MODO_TEXTO", True)
    enviado = {}

    def enviar(url, json, timeout):
        enviado.update(json)
        return Resposta(dados={"message": {"role": "assistant", "content": "ok"}})

    assistente.pedir_local([{"role": "user", "content": "pensa fundo nisso"}], enviar=enviar)
    # ligado: raciocina e não corta a resposta
    assert enviado["think"] is True and enviado["options"]["num_predict"] == -1


def test_modelo_que_falta_e_erro_claro():
    with pytest.raises(assistente.FalhaCerebro, match="Não achei meu cérebro"):
        assistente.pedir_local([], enviar=lambda *a, **k: Resposta(404, texto="model not found"))


def test_ollama_desligado_vira_fala_e_nao_chama_outra_ia(monkeypatch):
    import httpx

    def caiu(*a, **k):
        raise httpx.ConnectError("recusado")

    monkeypatch.setattr(httpx, "post", caiu)
    monkeypatch.setattr(assistente, "pensar_gemini", lambda *a: pytest.fail("chamou o Gemini"))
    monkeypatch.setattr(assistente, "pensar_compat", lambda *a: pytest.fail("chamou outra IA"))
    monkeypatch.setattr(assistente, "pensar_claude", lambda *a: pytest.fail("chamou o Claude"))
    monkeypatch.setattr(assistente, "montar_sistema", lambda: "s")
    monkeypatch.setattr(assistente, "buscar_skills", lambda f: "")
    monkeypatch.setattr(assistente, "buscar_notas", lambda f: "")
    assert "cérebro está desligado" in assistente.pensar("oi")


def test_endereco_de_fora_sem_https_e_recusado(monkeypatch):
    monkeypatch.setattr(assistente, "LOCAL_URL", "http://192.168.0.9:11434")
    with pytest.raises(assistente.FalhaCerebro, match="deste computador"):
        assistente.pedir_local([], enviar=lambda *a, **k: pytest.fail("enviou para fora"))


def test_voz_e_so_a_dora(monkeypatch, tmp_path):
    monkeypatch.setattr(assistente, "gerar_dora", lambda texto, arq: False)  # Dora indisponível

    def proibido(*a, **k):
        raise AssertionError("usou voz da nuvem")

    import httpx

    monkeypatch.setattr(httpx, "post", proibido)
    monkeypatch.setitem(sys.modules, "edge_tts", None)  # importar falharia se tentasse
    assert assistente.gerar_audio("oi", tmp_path / "fala") is None  # fica só a resposta na tela


def test_fish_nao_fala_no_modo_proprio(monkeypatch):
    monkeypatch.setattr(assistente, "falar_elevenlabs", lambda *a: pytest.fail("usou a Fish"))
    ditas = []
    monkeypatch.setattr(assistente, "falar_pc", lambda texto, parar=None: ditas.append(texto))
    monkeypatch.setattr(assistente, "falar_celular", lambda texto, parar=None: ditas.append(texto))
    assistente.falar("Oi.")
    assert ditas == ["Oi."]


def test_voz_da_fish_quando_escolhida(monkeypatch):
    monkeypatch.setenv("TANYA_VOZ_FISH", "1")
    pela_fish = []
    monkeypatch.setattr(assistente, "falar_elevenlabs", lambda t, parar: pela_fish.append(t) or True)
    monkeypatch.setattr(assistente, "falar_pc", lambda *a, **k: pytest.fail("não usou a Fish"))
    assistente.falar("Oi.")
    assert pela_fish == ["Oi."]
    assert [n for n, _ in assistente.cerebros()] == ["cérebro próprio"]  # o cérebro continua só dela


def test_pesquisa_na_internet_volta_para_o_cerebro_dela(monkeypatch):
    pedidos = []

    def cerebro(pedido):
        pedidos.append(pedido)
        return "<pesquisar>clima São Paulo hoje</pesquisar>" if len(pedidos) == 1 else "Vai chover, leva guarda-chuva."

    monkeypatch.setattr(assistente, "pesquisar_web", lambda q: f"- Climatempo: chuva à tarde em {q}")
    assert assistente.responder_com_pesquisa(cerebro("vai chover?"), "vai chover?", cerebro) == \
        "Vai chover, leva guarda-chuva."
    assert "Resultados da internet" in pedidos[1] and "chuva à tarde" in pedidos[1]


def test_sem_internet_ela_avisa_e_responde_sozinha(monkeypatch):
    monkeypatch.setattr(assistente, "pesquisar_web", lambda q: None)
    pedidos = []

    def cerebro(pedido):
        pedidos.append(pedido)
        return "Estou sem internet, mas acho que vai chover."

    texto = assistente.responder_com_pesquisa("<pesquisar>clima</pesquisar>", "vai chover?", cerebro)
    assert texto.startswith("Estou sem internet") and "não funcionou" in pedidos[0]


def test_internet_desligada_nem_tenta(monkeypatch):
    monkeypatch.setenv("TANYA_INTERNET", "0")
    monkeypatch.setattr(assistente, "pesquisar_web", lambda q: pytest.fail("pesquisou com a internet desligada"))
    assistente.responder_com_pesquisa("<pesquisar>x</pesquisar>", "p", lambda p: "ok")


def test_anotacao_sem_fechar_nao_vira_fala(monkeypatch, tmp_path):
    monkeypatch.setattr(assistente, "COFRE", tmp_path)
    texto = assistente.guardar_no_cerebro("É 144, idiota. <lembrar>o Comandante gosta de contas")
    assert texto.strip() == "É 144, idiota."
    assert assistente.limpar_para_fala("Leva guarda-chuva.<br/>Sério.") == "Leva guarda-chuva. Sério."


def test_pesquisa_sem_conexao_devolve_none():
    def caiu(q, n):
        raise OSError("sem rede")

    assert assistente.pesquisar_web("x", buscar=caiu) is None


def test_ouvido_ignora_frase_inventada_no_silencio(monkeypatch):
    class Parte:
        def __init__(self, t):
            self.text = t

    class Whisper:
        def __init__(self, texto):
            self.texto = texto

        def transcribe(self, amostras, **k):
            assert k["language"] == "pt"
            return [Parte(self.texto)], None

    monkeypatch.setattr(assistente, "carregar_whisper", lambda: Whisper(" Tanya, que horas são?"))
    assert assistente.transcrever_local(b"\x00\x00" * 1600) == "Tanya, que horas são?"
    monkeypatch.setattr(assistente, "carregar_whisper", lambda: Whisper("Legendas pela comunidade Amara.org"))
    assert assistente.transcrever_local(b"\x00\x00" * 1600) == ""


def test_conversa_longa_e_resumida_para_caber_no_cerebro():
    sistema = {"role": "system", "content": "instrucoes " * 300}
    antigas = [{"role": "user" if i % 2 == 0 else "assistant", "content": "fala antiga " * 300} for i in range(20)]
    pedido = {"role": "user", "content": "notas " * 3000 + "PERGUNTA FINAL"}
    ms = assistente.caber_no_contexto([sistema] + antigas + [pedido], limite=4096)
    assert ms[0] is sistema and ms[-1]["content"].endswith("PERGUNTA FINAL")
    assert sum(len(m["content"]) for m in ms) / 3 <= 4096 - 1500 + 50


def test_pedido_ao_ollama_abre_memoria_maior(monkeypatch):
    enviado = {}

    def enviar(url, json, timeout):
        enviado.update(json)

        class R:
            status_code = 200

            def json(self):
                return {"message": {"content": "oi"}}
        return R()

    assistente.pedir_local([{"role": "user", "content": "oi"}], enviar=enviar)
    assert enviado["options"]["num_ctx"] >= 8192
