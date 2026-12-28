"""Voz ElevenLabs ou Fish Audio com streaming, e como interromper a fala.

Só usa a biblioteca padrão; no computador o som sai pelo PyAudio (o mesmo do microfone) e no
celular pelo mpv.
"""

import array
import datetime
import json
import math
import os
import re
import subprocess
import time
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.elevenlabs.io"
API_FISH = "https://api.fish.audio"
TAXA = 24000  # pcm_24000 vale em todos os planos
ARQ_USO = Path(__file__).resolve().parent / ".voz-uso.json"


class FalhaVoz(Exception):
    def __init__(self, mensagem: str, tocou: bool = False):
        super().__init__(mensagem)
        self.tocou = tocou  # já saiu som: não repetir a frase com outra voz


def _env(nome: str) -> str:
    return os.getenv(nome, "").strip()


def _tem(prefixo: str) -> bool:
    return bool(_env(f"{prefixo}_API_KEY") or _env(f"{prefixo}_VOICE_ID"))


def configurada() -> bool:
    return _tem("ELEVENLABS") or _tem("FISH")


def servico() -> str:
    """"elevenlabs" ou "fish". Com as duas configuradas, ASSISTENTE_VOZ_SERVICO decide."""
    escolha = _env("ASSISTENTE_VOZ_SERVICO").lower()
    if escolha in ("elevenlabs", "fish"):
        return escolha
    return "fish" if _tem("FISH") and not _tem("ELEVENLABS") else "elevenlabs"


def nome_do_servico() -> str:
    return "Fish Audio" if servico() == "fish" else "ElevenLabs"


def sem_reserva() -> bool:
    return "1" in (_env("ASSISTENTE_VOZ_SEM_RESERVA"), _env("ELEVENLABS_SEM_RESERVA"))


def _numero(nome: str, padrao: float, minimo: float, maximo: float) -> float:
    try:
        v = float(_env(nome).replace(",", ".") or padrao)
    except ValueError:
        return padrao
    return min(max(v, minimo), maximo)


def ajustes() -> dict:
    return {
        "stability": _numero("ELEVENLABS_ESTABILIDADE", 0.45, 0, 1),  # menor = mais expressiva
        "similarity_boost": _numero("ELEVENLABS_SEMELHANCA", 0.75, 0, 1),
        "style": _numero("ELEVENLABS_ESTILO", 0.0, 0, 1),
        "speed": _numero("ELEVENLABS_VELOCIDADE", 1.0, 0.7, 1.2),
    }


def _contar_uso(caracteres: int) -> None:
    """Os serviços cobram pelo texto: há um teto por dia neste aparelho."""
    padrao = _numero("ELEVENLABS_LIMITE_CARACTERES_DIA", 20000, 0, 10_000_000)
    limite = int(_numero("ASSISTENTE_VOZ_LIMITE_CARACTERES_DIA", padrao, 0, 10_000_000))
    hoje = datetime.date.today().isoformat()
    try:
        uso = json.loads(ARQ_USO.read_text(encoding="utf-8"))
        usados = int(uso["caracteres"]) if uso["dia"] == hoje else 0
    except (OSError, ValueError, KeyError, TypeError):
        usados = 0
    if usados + caracteres > limite:
        raise FalhaVoz(f"limite diário de {limite} caracteres atingido")
    ARQ_USO.write_text(json.dumps({"dia": hoje, "caracteres": usados + caracteres}), encoding="utf-8")


# Fish lenta ou fora: não segura a conversa. Desiste rápido, a reserva fala, e depois tenta de novo.
PAUSA_FISH = 180  # segundos sem tentar depois de uma demora
_fish_parada_ate = 0.0


def _pedir(caminho: str, corpo: dict | None = None, enviar=None, cabecalhos=None):
    fish = servico() == "fish"
    nome_chave = "FISH_API_KEY" if fish else "ELEVENLABS_API_KEY"
    chave = _env(nome_chave)
    if not chave:
        raise FalhaVoz(f"falta {nome_chave}")
    global _fish_parada_ate
    if fish and time.monotonic() < _fish_parada_ate:
        raise FalhaVoz("a Fish Audio está lenta; uso a reserva e tento de novo daqui a pouco")
    espera = _numero("FISH_ESPERA", 10, 3, 120) if fish else 30
    credencial = {"Authorization": f"Bearer {chave}"} if fish else {"xi-api-key": chave}
    pedido = urllib.request.Request(
        (API_FISH if fish else API) + caminho,
        None if corpo is None else json.dumps(corpo).encode(),
        {**credencial, "Content-Type": "application/json", **(cabecalhos or {})})
    try:
        return (enviar or urllib.request.urlopen)(pedido, timeout=espera)
    except urllib.error.HTTPError as e:
        motivo = {401: "chave recusada ou sem créditos", 402: "sem crédito para este modelo",
                  404: "Voice ID não encontrado",
                  429: "muitos pedidos"}.get(e.code, "pedido recusado")
        raise FalhaVoz(f"{motivo} (erro {e.code})") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        if fish:
            _fish_parada_ate = time.monotonic() + PAUSA_FISH
        raise FalhaVoz(f"sem conexão com a {nome_do_servico()}") from e


def listar_vozes(enviar=None) -> list[tuple[str, str]]:
    """Vozes da sua conta. Na ElevenLabs, inclui as que você adicionou pela Voice Library."""
    if servico() == "fish":
        with _pedir("/model?self=true&page_size=100", enviar=enviar) as r:
            return [(v["_id"], v["title"]) for v in json.load(r)["items"]]
    with _pedir("/v2/voices?page_size=100", enviar=enviar) as r:
        return [(v["voice_id"], v["name"]) for v in json.load(r)["voices"]]


# ------------------------------ TOM DA FALA ------------------------------
# A resposta pode trazer marcas de tom, como "[whispering] Não conta pra ninguém." ou
# "<whisper>só pra você</whisper>". A voz é a mesma: muda só o jeito de falar.
_MARCA = re.compile(r"\[\s*[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ ,'-]{0,40}\]")
_ESCOPO = re.compile(r"</?(?:whisper|emphasis|soft|fast|slow|stress|forceful)>", re.I)
# ElevenLabs v3 tem nomes próprios; o que não está aqui ela não entende e é tirado
_ELEVEN_V3 = {"whispering": "whispers", "whisper": "whispers", "whispers": "whispers",
"soft tone": "softly",
              "laughing": "laughs", "laugh": "laughs", "sighing": "sighs", "sigh": "sighs",
              "shouting": "shouts", "sarcastic": "sarcastic", "excited": "excited",
              "angry": "angry", "sad": "sad", "curious": "curious", "calm": "calm",
              "confident": "confident", "embarrassed": "embarrassed", "disdainful": "dismissive"}


def tons_ligados() -> bool:
    return _env("ASSISTENTE_VOZ_TONS") != "0"


def sem_tons(texto: str) -> str:
    """O texto sem as marcas: para a tela e para as vozes que não entendem."""
    texto = _ESCOPO.sub("", _MARCA.sub("", texto))
    return re.sub(r"\s{2,}", " ", texto).strip()


def _tons_fish(texto: str) -> str:
    modelo = _env("FISH_MODELO") or "s3-pro-free"
    if modelo == "s1":  # o antigo usa parênteses e não tem as marcas de trecho
        return _ESCOPO.sub("", _MARCA.sub(lambda m: f"({m.group()[1:-1].strip()})", texto))
    if modelo.startswith(("s3", "drama")):
        return texto
    return _ESCOPO.sub("", texto)  # s2: colchetes sim, marcas de trecho não


def _tons_eleven(texto: str) -> str:
    if not (_env("ELEVENLABS_MODELO") or "").startswith("eleven_v3"):
        return sem_tons(texto)  # os outros modelos leriam a marca em voz alta

    def trocar(m):
        nome = _ELEVEN_V3.get(m.group()[1:-1].strip().lower())
        return f"[{nome}]" if nome else ""

    texto = _ESCOPO.sub("", re.sub(r"<whisper>", "[whispers] ", texto, flags=re.I))
    return re.sub(r"\s{2,}", " ", _MARCA.sub(trocar, texto)).strip()


def com_tons(texto: str) -> str:
    """Passa as marcas para o jeito que o serviço configurado entende."""
    if not tons_ligados():
        return sem_tons(texto)
    return _tons_fish(texto) if servico() == "fish" else _tons_eleven(texto)


def _abrir_fish(texto: str, formato: str, enviar=None):
    voz_id = _env("FISH_VOICE_ID")
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,64}", voz_id):
        raise FalhaVoz("FISH_VOICE_ID ausente ou inválido (veja --vozes)")
    texto = com_tons(texto)[:4000]
    _contar_uso(len(texto))
    tipo, taxa = formato.split("_")[:2]  # "pcm_24000" ou "mp3_44100_128"
    corpo = {"text": texto, "reference_id": voz_id, "format": tipo, "sample_rate": int(taxa),
             "latency": "balanced", "temperature": _numero("FISH_TEMPERATURA", 0.7, 0, 1),
             "prosody": {"speed": _numero("FISH_VELOCIDADE", 1.0, 0.5, 2.0)}}
    # o padrão é o modelo gratuito: não gasta crédito sem você pedir
    return _pedir("/v1/tts", corpo, enviar, {"model": _env("FISH_MODELO") or "s3-pro-free"})


def _abrir_audio(texto: str, formato: str, enviar=None):
    if servico() == "fish":
        return _abrir_fish(texto, formato, enviar)
    voz_id = _env("ELEVENLABS_VOICE_ID")
    if not re.fullmatch(r"[A-Za-z0-9]{10,40}", voz_id):
        raise FalhaVoz("ELEVENLABS_VOICE_ID ausente ou inválido (veja --vozes)")
    texto = com_tons(texto)[:4000]
    _contar_uso(len(texto))
    return _pedir(f"/v1/text-to-speech/{voz_id}/stream?output_format={formato}",
                  {"text": texto, "model_id": _env("ELEVENLABS_MODELO") or "eleven_flash_v2_5",
                   "voice_settings": ajustes()}, enviar)


def _pedacos(resposta):
    ler = getattr(resposta, "read1", resposta.read)  # entrega o que já chegou
    while True:
        try:
            dados = ler(4096)
        except OSError as e:
            raise FalhaVoz("a conexão caiu no meio da fala") from e
        if not dados:
            return
        yield dados


def tocar_pcm(texto: str, escrever, parar, enviar=None) -> None:
    """Toca conforme chega. escrever(bytes) vai para a caixa de som; parar() interrompe."""
    tocou, sobra = False, b""
    with _abrir_audio(texto, f"pcm_{TAXA}", enviar) as resposta:
        try:
            for dados in _pedacos(resposta):
                dados = sobra + dados
                corte = len(dados) - len(dados) % 2  # amostras de 2 bytes
                dados, sobra = dados[:corte], dados[corte:]
                for i in range(0, len(dados), 2400):  # 50 ms: a interrupção responde rápido
                    if parar():
                        return
                    escrever(dados[i:i + 2400])
                    tocou = True
        except FalhaVoz as e:
            raise FalhaVoz(str(e), tocou) from e


def falar_no_pc(texto: str, parar) -> None:
    try:
        import pyaudio
    except ImportError as e:
        raise FalhaVoz("instale o pyaudio para tocar a voz") from e
    audio = pyaudio.PyAudio()
    try:
        saida = audio.open(format=pyaudio.paInt16, channels=1, rate=TAXA, output=True)
        try:
            tocar_pcm(texto, saida.write, parar)
        finally:
            saida.close()
    finally:
        audio.terminate()


def falar_no_celular(texto: str, parar, abrir=subprocess.Popen) -> None:
    """Manda o MP3 para o mpv conforme chega."""
    tocou = False
    with _abrir_audio(texto, "mp3_44100_128") as resposta:
        tocador = abrir(["mpv", "--no-video", "--really-quiet", "--no-terminal", "-"],
                        stdin=subprocess.PIPE)
        try:
            for dados in _pedacos(resposta):
                if parar():
                    tocador.kill()
                    return
                tocador.stdin.write(dados)
                tocou = True
            tocador.stdin.close()
            while tocador.poll() is None:
                if parar():
                    tocador.kill()
                    return
                threading.Event().wait(0.05)
        except FalhaVoz as e:
            tocador.kill()
            raise FalhaVoz(str(e), tocou) from e
        except BrokenPipeError as e:
            raise FalhaVoz("o mpv parou", tocou) from e


# ------------------------------ INTERRUPÇÃO ------------------------------
def _enter_apertado() -> bool:
    """Alguém apertou uma tecla (Windows) ou Enter (Linux/Termux)? Sem bloquear."""
    if not sys.stdin or not sys.stdin.isatty():
        return False
    if os.name == "nt":
        import msvcrt

        if not msvcrt.kbhit():
            return False
        while msvcrt.kbhit():
            msvcrt.getwch()
        return True
    import select

    if not select.select([sys.stdin], [], [], 0)[0]:
        return False
    sys.stdin.readline()
    return True


def volume(dados: bytes) -> float:
    a = array.array("h", dados[:len(dados) - len(dados) % 2])
    return math.sqrt(sum(x * x for x in a) / len(a)) if a else 0.0


class Interruptor:
    """Chame como função durante a fala; devolve True (e continua True) para parar.

    Sempre aceita o teclado. Com ASSISTENTE_INTERROMPER_POR_VOZ=1 também escuta o microfone:
    use só com FONE DE OUVIDO, senão ela ouve a própria voz e se interrompe.
    """

    def __init__(self, por_voz: bool | None = None, tecla=_enter_apertado):
        self.parou, self._tecla = False, tecla
        self._fim = threading.Event()
        self._por_voz = _env("ASSISTENTE_INTERROMPER_POR_VOZ") == "1" if por_voz is None else por_voz

    def __enter__(self):
        if self._por_voz:
            threading.Thread(target=self._escutar, daemon=True).start()
        return self

    def __exit__(self, *_):
        self._fim.set()

    def __call__(self) -> bool:
        if not self.parou and self._tecla():
            self.parou = True
        return self.parou

    def ouvir_amostras(self, pedacos, limiar: float, seguidos: int = 4) -> None:
        altos = 0
        for dados in pedacos:
            altos = altos + 1 if volume(dados) > limiar else 0  # um estalo só não conta
            if altos >= seguidos:
                self.parou = True
            if self.parou or self._fim.is_set():
                return

    def _escutar(self) -> None:
        try:
            import pyaudio

            audio = pyaudio.PyAudio()
            entrada = audio.open(format=pyaudio.paInt16, channels=1, rate=16000, input=True,
                                 frames_per_buffer=800)
            try:
                self.ouvir_amostras(iter(lambda: entrada.read(800, exception_on_overflow=False), None),
                                    _numero("ASSISTENTE_LIMIAR_VOZ", 1500, 100, 30000))
            finally:
                entrada.close()
                audio.terminate()
        except Exception as e:  # sem microfone: o teclado continua valendo
            print(f"  [interrupção por voz indisponível] {type(e).__name__}")
