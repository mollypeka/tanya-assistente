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
                 "ELEVENLABS_LIMITE_CARACTERES_DIA", "ELEVENLABS_SEM_RESERVA"):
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
