"""Voz e interrupção. A ElevenLabs, a caixa de som e o microfone são substituídos."""

import array
import io
import json
import sys
import urllib.error
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import assistente  # noqa: E402
import voz  # noqa: E402


class Resposta(io.BytesIO):
    def read1(self, n=-1):  # pedaços pequenos e ímpares, como chegam da rede
        return io.BytesIO.read(self, 4001)


@pytest.fixture(autouse=True)
def ambiente(monkeypatch, tmp_path):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "chave-de-teste")
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "vozDeTeste123")
    for nome in ("ELEVENLABS_MODELO", "ELEVENLABS_VELOCIDADE", "ELEVENLABS_ESTABILIDADE",
                 "ELEVENLABS_LIMITE_CARACTERES_DIA", "ELEVENLABS_SEM_RESERVA", "FISH_API_KEY",
                 "FISH_VOICE_ID", "FISH_MODELO", "FISH_VELOCIDADE", "FISH_TEMPERATURA",
                 "ASSISTENTE_VOZ_SERVICO", "ASSISTENTE_VOZ_SEM_RESERVA",
                 "ASSISTENTE_VOZ_LIMITE_CARACTERES_DIA", "ASSISTENTE_VOZ_TONS"):
        monkeypatch.delenv(nome, raising=False)
    monkeypatch.setattr(voz, "ARQ_USO", tmp_path / "uso.json")
    monkeypatch.setattr(assistente, "_aviso_elevenlabs", False)


def test_pedido_de_streaming_e_toca_tudo(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_VELOCIDADE", "9")  # fora da faixa: vai para o máximo
    audio, saida, pedidos = bytes(range(256)) * 40, [], []

    def enviar(pedido, timeout):
        pedidos.append(pedido)
        return Resposta(audio)

    voz.tocar_pcm("Olá, Comandante.", saida.append, lambda: False, enviar)
    assert b"".join(saida) == audio and all(len(p) % 2 == 0 for p in saida)
    p = pedidos[0]
    assert p.full_url == ("https://api.elevenlabs.io/v1/text-to-speech/vozDeTeste123/stream"
                          "?output_format=pcm_24000")
    assert p.get_header("Xi-api-key") == "chave-de-teste"
    corpo = json.loads(p.data)
    assert corpo["model_id"] == "eleven_flash_v2_5" and corpo["voice_settings"]["speed"] == 1.2


def test_interromper_corta_o_audio():
    saida = []
    voz.tocar_pcm("oi", saida.append, lambda: len(saida) >= 3, lambda p, timeout: Resposta(bytes(100_000)))
    assert len(saida) == 3


def test_erros_e_limite(monkeypatch):
    def recusa(pedido, timeout):
        raise urllib.error.HTTPError(pedido.full_url, 401, "x", {}, io.BytesIO())

    with pytest.raises(voz.FalhaVoz, match="chave recusada"):
        voz.tocar_pcm("oi", print, lambda: False, recusa)
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "../../v1/user")
    with pytest.raises(voz.FalhaVoz, match="VOICE_ID"):
        voz.tocar_pcm("oi", print, lambda: False, recusa)
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "vozDeTeste123")
    monkeypatch.setenv("ELEVENLABS_LIMITE_CARACTERES_DIA", "5")
    with pytest.raises(voz.FalhaVoz, match="limite"):
        voz.tocar_pcm("texto comprido", print, lambda: False, recusa)


def test_no_celular_o_mpv_e_morto_na_interrupcao(monkeypatch):
    class Mpv:
        def __init__(self, *a, **kw):
            self.stdin, self.morto = io.BytesIO(), False

        def kill(self):
            self.morto = True

        def poll(self):
            return None

    criados = []
    monkeypatch.setattr(voz, "_pedir", lambda *a, **k: Resposta(bytes(50_000)))
    voz.falar_no_celular("oi", lambda: bool(criados and criados[0].stdin.tell()),
                         lambda *a, **kw: criados.append(Mpv()) or criados[-1])
    assert criados[0].morto


def test_teclado_e_voz_interrompem():
    teclas = iter([False, True])
    with voz.Interruptor(por_voz=False, tecla=lambda: next(teclas)) as parar:
        assert [parar(), parar(), parar()] == [False, True, True]

    alto = array.array("h", [8000] * 800).tobytes()
    baixo = array.array("h", [100] * 800).tobytes()
    i = voz.Interruptor(por_voz=False, tecla=lambda: False)
    i.ouvir_amostras([alto, baixo, alto, alto, alto], limiar=1500)
    assert not i()  # três seguidos ainda não bastam
    i.ouvir_amostras([alto] * 4, limiar=1500)
    assert i()


def test_falha_avisa_antes_de_usar_a_reserva(monkeypatch, capsys):
    ditas = []
    monkeypatch.setattr(assistente, "NO_CELULAR", False)
    monkeypatch.setattr(assistente, "falar_pc", lambda t, parar=None: ditas.append(t))

    def falha(texto, parar):
        raise voz.FalhaVoz("chave recusada")

    monkeypatch.setattr(voz, "falar_no_pc", falha)
    assistente.falar("Primeira.")
    assistente.falar("Segunda.")
    assert "voz principal falhou" in ditas[0] and ditas[1:] == ["Primeira.", "Segunda."]
    assert "ElevenLabs falhou" in capsys.readouterr().out

    ditas.clear()
    monkeypatch.setenv("ELEVENLABS_SEM_RESERVA", "1")
    assistente.falar("Terceira.")
    assert ditas == []


def test_sem_elevenlabs_nada_muda(monkeypatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY")
    monkeypatch.delenv("ELEVENLABS_VOICE_ID")
    ditas = []
    monkeypatch.setattr(assistente, "NO_CELULAR", False)
    monkeypatch.setattr(assistente, "falar_pc", lambda t, parar=None: ditas.append(t))
    assistente.falar("Oi.")
    assert ditas == ["Oi."]


def test_fish_audio(monkeypatch):
    monkeypatch.setenv("FISH_API_KEY", "chave-fish-de-teste")
    monkeypatch.setenv("FISH_VOICE_ID", "vozfish1234567890")
    assert voz.servico() == "elevenlabs"  # com as duas, a ElevenLabs continua sendo a principal
    monkeypatch.setenv("ASSISTENTE_VOZ_SERVICO", "fish")
    pedidos, saida = [], []

    def enviar(pedido, timeout):
        pedidos.append(pedido)
        return Resposta(bytes(5000))

    voz.tocar_pcm("Olá.", saida.append, lambda: False, enviar)
    p = pedidos[0]
    assert p.full_url == "https://api.fish.audio/v1/tts" and len(b"".join(saida)) == 5000
    assert p.get_header("Authorization") == "Bearer chave-fish-de-teste"
    assert p.get_header("Model") == "s3-pro-free" and p.get_header("Xi-api-key") is None
    corpo = json.loads(p.data)
    assert corpo["reference_id"] == "vozfish1234567890"
    assert (corpo["format"], corpo["sample_rate"]) == ("pcm", 24000)

    resposta = Resposta(json.dumps({"items": [{"_id": "abc", "title": "Minha voz"}]}).encode())
    assert voz.listar_vozes(lambda p, timeout: resposta) == [("abc", "Minha voz")]

    monkeypatch.delenv("ELEVENLABS_API_KEY")
    monkeypatch.delenv("ELEVENLABS_VOICE_ID")
    monkeypatch.delenv("ASSISTENTE_VOZ_SERVICO")
    assert voz.configurada() and voz.servico() == "fish"


FALA_COM_TONS = "[sarcastic] Ah, claro. <whisper>Que gênio.</whisper> [higher pitch] Sério?"


def _texto_enviado(monkeypatch, texto):
    pedidos = []
    voz.tocar_pcm(texto, lambda d: None, lambda: False,
                  lambda p, timeout: pedidos.append(p) or Resposta(bytes(10)))
    return json.loads(pedidos[0].data)["text"]


def test_tons_na_fish(monkeypatch):
    monkeypatch.setenv("ASSISTENTE_VOZ_SERVICO", "fish")
    monkeypatch.setenv("FISH_API_KEY", "chave-fish-de-teste")
    monkeypatch.setenv("FISH_VOICE_ID", "vozfish1234567890")
    assert _texto_enviado(monkeypatch, FALA_COM_TONS) == FALA_COM_TONS  # s3 entende tudo
    monkeypatch.setenv("FISH_MODELO", "s1")
    assert _texto_enviado(monkeypatch, FALA_COM_TONS) == (
        "(sarcastic) Ah, claro. Que gênio. (higher pitch) Sério?")
    monkeypatch.setenv("ASSISTENTE_VOZ_TONS", "0")
    assert _texto_enviado(monkeypatch, FALA_COM_TONS) == "Ah, claro. Que gênio. Sério?"


def test_tons_na_elevenlabs(monkeypatch):
    # o modelo padrão leria as marcas em voz alta: elas saem
    assert _texto_enviado(monkeypatch, FALA_COM_TONS) == "Ah, claro. Que gênio. Sério?"
    monkeypatch.setenv("ELEVENLABS_MODELO", "eleven_v3")
    assert _texto_enviado(monkeypatch, FALA_COM_TONS) == (
        "[sarcastic] Ah, claro. [whispers] Que gênio. Sério?")


def test_tela_e_voz_reserva_sem_marcas(monkeypatch, capsys):
    monkeypatch.delenv("ELEVENLABS_API_KEY")
    monkeypatch.delenv("ELEVENLABS_VOICE_ID")
    ditas = []
    monkeypatch.setattr(assistente, "NO_CELULAR", False)
    monkeypatch.setattr(assistente, "falar_pc", lambda t, parar=None: ditas.append(t))
    texto = assistente.limpar_para_fala("**[whispering]** Oi, <whisper>idiota</whisper>.")
    assert texto == "[whispering] Oi, <whisper>idiota</whisper>."
    assistente.falar(texto)
    assert ditas == ["Oi, idiota."] and f"{assistente.NOME}: Oi, idiota." in capsys.readouterr().out


@pytest.mark.parametrize("com_servico", [True, False])
def test_comando_testar_voz(monkeypatch, com_servico, tmp_path):
    ditas = []
    monkeypatch.setattr(assistente, "DORA_PASTA", tmp_path)  # sem a Dora baixada neste teste
    if not com_servico:
        monkeypatch.delenv("ELEVENLABS_API_KEY")
        monkeypatch.delenv("ELEVENLABS_VOICE_ID")
    monkeypatch.setattr(assistente, "falar", ditas.append)
    monkeypatch.setattr(assistente, "falar_elevenlabs", lambda t, parar: ditas.append(t))
    monkeypatch.setattr(assistente.time, "sleep", lambda s: None)
    for nome in ("VOZ", "TOM_HZ", "VELOCIDADE", "USAR_DORA"):
        monkeypatch.setattr(assistente, nome, getattr(assistente, nome))
    assistente.testar_voz()
    assert len(ditas) == (1 if com_servico else len(assistente.ESTILOS_VOZ))


def test_sem_microfone_passa_para_o_modo_digitado(monkeypatch):
    import speech_recognition

    def sem_aparelho():
        raise OSError("No Default Input Device Available")

    modos = []
    monkeypatch.setattr(speech_recognition, "Microphone", sem_aparelho)
    monkeypatch.setattr(assistente, "NO_CELULAR", False)
    monkeypatch.setattr(assistente, "preparar_cofre", lambda: None)
    monkeypatch.setattr(assistente, "nova_conversa", lambda: None)
    monkeypatch.setattr(assistente, "refletir", lambda: None)
    monkeypatch.setattr(assistente, "conversar", lambda texto, enter: modos.append(texto))
    monkeypatch.setattr(sys, "argv", ["assistente.py"])
    assistente.main()
    assert modos == [True]
