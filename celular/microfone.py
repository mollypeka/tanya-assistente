"""Microfone contínuo no celular (Termux): ouve sem apertar tecla e deixa interromper falando.

Como funciona:
- O app Termux:API grava o microfone num arquivo AMR-WB, que é escrito aos pouquinhos.
- O ffmpeg lê esse arquivo enquanto ele cresce e entrega o som cru (16 kHz) para o Python.
- O Python mede o volume a cada 50 ms: sabe quando você começa e quando para de falar.
- Enquanto a Tanya fala, se o seu volume passar do eco da voz dela, ela para (interrupção).
- O que você falou vai para o Gemini transcrever (entende sotaque e gíria).

Ajustes (no ~/.bashrc, opcionais):
  ASSISTENTE_MIC=0                desliga e volta ao jeito antigo (Enter + reconhecimento do Android)
  ASSISTENTE_MIC_FONTE=6          6 = reconhecimento (o padrão: divide o microfone com outros apps);
                                  7 = chamada de voz (corta eco, mas bloqueia o microfone dos outros apps)
  ASSISTENTE_SILENCIO=1.0         segundos de silêncio para ela entender que você terminou
  ASSISTENTE_PALAVRAS=a,b,c       nomes e palavras suas para ela entender melhor (além dos de sempre)
  ASSISTENTE_SENSIBILIDADE=3      menor = ouve mais baixo (e mais barulho); maior = precisa falar mais alto
  ASSISTENTE_INTERROMPER=2.5      menor = interrompe mais fácil; maior = só com voz bem mais alta que a dela
"""

import array
import atexit
import base64
import collections
import difflib
import io
import json
import math
import unicodedata
import os
import queue
import shutil
import subprocess
import tempfile
import threading
import time
import wave
from pathlib import Path

TAXA = 16000
BLOCO = 1600            # 50 ms de som (16 bits, mono)
BLOCOS_POR_SEG = 20


def _num(nome: str, padrao: float, minimo: float, maximo: float) -> float:
    try:
        v = float(os.getenv(nome, "").replace(",", ".") or padrao)
    except ValueError:
        return padrao
    return min(max(v, minimo), maximo)


def volume(dados: bytes) -> float:
    a = array.array("h", dados[:len(dados) - len(dados) % 2])
    return math.sqrt(sum(x * x for x in a) / len(a)) if a else 0.0


def _termux_api() -> str | None:
    prefixo = os.environ.get("PREFIX", "")
    caminho = Path(prefixo) / "libexec" / "termux-api"
    return str(caminho) if caminho.exists() else None


def disponivel() -> tuple[bool, str]:
    if os.getenv("ASSISTENTE_MIC", "1").strip() == "0":
        return False, "desligado (ASSISTENTE_MIC=0)"
    if not shutil.which("ffmpeg"):
        return False, "falta o ffmpeg (pkg install ffmpeg)"
    if not _termux_api():
        return False, "falta o termux-api (pkg install termux-api)"
    return True, ""


class Microfone:
    def __init__(self):
        self.ativo = False
        self.fila: queue.Queue = queue.Queue()
        self.ruido = 300.0               # nível do silêncio do ambiente (calibrado no início)
        self.interrompeu = False         # ela foi cortada pela sua voz?
        self.inicio_frase: list = []     # o começo do que você falou quando interrompeu
        self.digitado: queue.Queue = queue.Queue()  # texto que você escreveu na caixinha dela
        self.surdo_ate = 0.0             # enquanto ela comenta algo sozinha, não se ouve
        self.capturando = False          # você está no meio de uma frase
        self._fim = threading.Event()
        self._vigia: threading.Thread | None = None
        self._vigiando = threading.Event()
        self._som_desde: float | None = None
        self._arq: Path | None = None
        self._ffmpeg = None
        self._sock = None
        self.fonte = ""                  # "app" (ouvido do app Tanya Device) ou "termux"

    # ---------------- ligar / desligar ----------------
    # ---------------- ouvido do app (funciona com o Termux em segundo plano) ----------------
    def _conectar_app(self):
        import socket
        token = os.getenv("TANYA_DEVICE_TOKEN", "").strip()
        if not token:
            return None
        porta = int(os.getenv("TANYA_MIC_PORTA", "8834") or 8834)
        try:
            so = socket.create_connection(("127.0.0.1", porta), timeout=2)
            so.sendall(f"GET /mic HTTP/1.1\r\nHost: 127.0.0.1\r\nX-Tanya-Token: {token}\r\n\r\n".encode())
            cab = b""
            while b"\r\n\r\n" not in cab and len(cab) < 4000:
                pedaco = so.recv(1)
                if not pedaco:
                    break
                cab += pedaco
            if b" 200 " not in cab.split(b"\r\n")[0]:
                so.close()
                if b" 401 " in cab:
                    print("  [microfone] o app Tanya Device recusou o token: confira o TANYA_DEVICE_TOKEN")
                return None
            so.settimeout(10)
            return so
        except OSError:
            return None

    def _ler_app(self) -> None:
        """Lê o som que o app manda; se o app cair, tenta reconectar."""
        resto, avisou = b"", False
        while not self._fim.is_set():
            so = self._sock
            try:
                dados = so.recv(BLOCO) if so else b""
            except OSError:
                dados = b""
            if not dados:
                if not avisou:
                    avisou = True
                    print("  [microfone] perdi o ouvido do app. Abra o app Tanya Device uma vez para religar.")
                time.sleep(2)
                self._sock = self._conectar_app()
                continue
            if avisou:
                avisou = False
                print("  [microfone] ouvido do app de volta.")
            resto += dados
            while len(resto) >= BLOCO:
                bloco, resto = resto[:BLOCO], resto[BLOCO:]
                self.fila.put((bloco, volume(bloco)))

    def iniciar(self) -> bool:
        if os.getenv("ASSISTENTE_MIC_APP", "1").strip() != "0":
            self._sock = self._conectar_app()
            if self._sock:
                self.fonte = "app"
                self._fim.clear()
                threading.Thread(target=self._ler_app, daemon=True).start()
                self.ativo = True
                atexit.register(self.parar)
                print("  [microfone] usando o ouvido do app Tanya Device (funciona fora do Termux)")
                return self._calibrar()
            if os.getenv("TANYA_DEVICE_TOKEN", "").strip():
                print("  [microfone] o ouvido do app não respondeu (abra o app Tanya Device e ligue o"
                      " 'Ouvido' em Ajustes). Usando o microfone do Termux, que só ouve com o Termux na tela.")
        self.fonte = "termux"
        ok, motivo = disponivel()
        if not ok:
            print(f"  [microfone] {motivo}")
            return False
        api = _termux_api()
        subprocess.run(["termux-microphone-record", "-q"], capture_output=True, timeout=15)
        self._arq = Path(tempfile.gettempdir()) / f"tanya_mic_{int(time.time())}.amr"
        self._arq.unlink(missing_ok=True)
        fonte = str(int(_num("ASSISTENTE_MIC_FONTE", 6, 0, 10)))
        r = subprocess.run(
            [api, "MicRecorder", "-a", "record", "--es", "file", str(self._arq),
             "--es", "encoder", "amr_wb", "--ei", "format", "4",  # 4 = AMR_WB puro (dá para ler enquanto grava)
             "--ei", "source", fonte, "--ei", "limit", "0"],
            capture_output=True, text=True, timeout=20,
        )
        saida = (r.stdout + r.stderr).strip()
        if "started" not in saida.lower():
            print(f"  [microfone] não consegui gravar: {saida[:300]}")
            print("  [dica] Dê permissão de MICROFONE ao app Termux:API (Configurações > Apps).")
            return False
        for _ in range(60):  # espera o arquivo aparecer
            if self._arq.exists() and self._arq.stat().st_size >= 9:
                break
            time.sleep(0.05)
        self._ffmpeg = subprocess.Popen(
            ["ffmpeg", "-loglevel", "error", "-fflags", "nobuffer", "-probesize", "32",
             "-analyzeduration", "0", "-f", "amr", "-i", "pipe:0",
             "-f", "s16le", "-ac", "1", "-ar", str(TAXA), "-flush_packets", "1", "pipe:1"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,  # sem "Broken pipe" ao fechar
        )
        self._fim.clear()
        threading.Thread(target=self._alimentar, daemon=True).start()
        threading.Thread(target=self._ler, daemon=True).start()
        self.ativo = True
        atexit.register(self.parar)
        return self._calibrar()

    def _calibrar(self) -> bool:
        """Mede o barulho do ambiente por ~1 s."""
        niveis = []
        fim = time.time() + 4
        while len(niveis) < BLOCOS_POR_SEG and time.time() < fim:
            try:
                _, nivel = self.fila.get(timeout=0.5)
                niveis.append(nivel)
            except queue.Empty:
                pass
        if not niveis:
            print("  [microfone] gravando, mas não chegou som nenhum. Usando o jeito antigo.")
            self.parar()
            return False
        niveis.sort()
        self.ruido = max(niveis[len(niveis) // 2], 3.0)
        print(f"  [microfone] ligado (ruído do ambiente: {int(self.ruido)})")
        return True

    def parar(self) -> None:
        if not self.ativo and self._ffmpeg is None and self._sock is None:
            return
        self.ativo = False
        self._fim.set()
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        if self.fonte == "app":
            return
        subprocess.run(["termux-microphone-record", "-q"], capture_output=True, timeout=15)
        if self._ffmpeg:
            self._ffmpeg.kill()
            self._ffmpeg = None
        if self._arq:
            self._arq.unlink(missing_ok=True)

    def _alimentar(self) -> None:
        """Lê o arquivo enquanto ele cresce e passa para o ffmpeg."""
        try:
            with open(self._arq, "rb") as f:
                while not self._fim.is_set():
                    dados = f.read(4096)
                    if dados:
                        self._ffmpeg.stdin.write(dados)
                        self._ffmpeg.stdin.flush()
                    else:
                        time.sleep(0.02)
        except (OSError, ValueError, AttributeError):
            pass

    def _ler(self) -> None:
        zeros, avisou = 0, False
        try:
            while not self._fim.is_set():
                dados = self._ffmpeg.stdout.read(BLOCO)
                if not dados:
                    break
                nivel = volume(dados)
                # som 100% zerado por vários segundos: o Android cortou o microfone (app em segundo plano)
                zeros = zeros + 1 if nivel == 0 else 0
                if zeros == BLOCOS_POR_SEG * 6 and not avisou:
                    avisou = True
                    print("  [microfone] o Android cortou o microfone com o Termux em segundo plano."
                          " Veja a dica 'ouvir fora do Termux' (tanya --diagnostico).")
                if nivel and avisou:
                    avisou = False
                    print("  [microfone] voltei a ouvir.")
                self.fila.put((dados, nivel))
        except (OSError, ValueError, AttributeError):
            pass

    def limpar(self) -> None:
        """Descarta o som antigo (o eco da fala dela, o tempo em que ela pensava...)."""
        while True:
            try:
                self.fila.get_nowait()
            except queue.Empty:
                return

    # ---------------- ouvir uma frase ----------------
    def limiar(self) -> float:
        # o microfone do celular chega bem baixo (silêncio ~10, voz ~60-150): o limite segue o ambiente
        return max(self.ruido * _num("ASSISTENTE_SENSIBILIDADE", 3, 1.3, 20), _num("ASSISTENTE_LIMIAR_MIN", 25, 1, 5000))

    def ouvir_frase(self, max_seg: float = 30, esperar_inicio: float = 0) -> bytes | str | None:
        """Espera você falar e devolve o som da frase (ou o texto que você digitou; None se parou).
        esperar_inicio: se > 0, desiste (devolve b"") se você não começar a falar nesse tempo."""
        limiar = self.limiar()
        # pausa curta no começo ("Tanya, ... abre o zap") não corta; depois de falar um pouco, corta mais rápido
        silencio_base = _num("ASSISTENTE_SILENCIO", 1.0, 0.4, 5)
        silencio_max = int(silencio_base * BLOCOS_POR_SEG)
        desiste = time.time() + esperar_inicio if esperar_inicio else 0
        antes = collections.deque(maxlen=12)  # 0,6 s antes de você começar (não corta a 1ª sílaba)
        frase, seguidos, silencio, com_voz = [], 0, 0, 0
        if self.inicio_frase:  # você interrompeu: já estava falando
            frase, self.inicio_frase, com_voz = list(self.inicio_frase), [], 8
        while self.ativo:
            if not frase and not self.digitado.empty():
                return self.digitado.get()
            if desiste and not frase and time.time() > desiste:
                return b""
            try:
                dados, nivel = self.fila.get(timeout=0.25)
            except queue.Empty:
                continue
            if time.time() < self.surdo_ate:  # é a voz dela comentando: ignora
                frase, seguidos = [], 0
                antes.clear()
                continue
            self.capturando = bool(frase)
            if not frase:
                antes.append(dados)
                if nivel > limiar:
                    seguidos += 1
                    if seguidos >= 3:  # ~150 ms de voz: começou
                        frase = list(antes)
                        silencio, com_voz = 0, seguidos
                        print("  [te ouvindo...]")
                else:
                    seguidos = max(0, seguidos - 1)  # a voz oscila: uma queda não zera
                    if seguidos == 0:
                        self.ruido = 0.97 * self.ruido + 0.03 * nivel  # acompanha o ambiente
                        limiar = self.limiar()
                continue
            frase.append(dados)
            silencio = silencio + 1 if nivel < limiar * 0.7 else 0
            if nivel > limiar:
                com_voz += 1
            # no começo da frase (menos de 1,5 s de voz) aceita uma pausa maior: você ainda está pensando
            limite = silencio_max + (int(0.5 * BLOCOS_POR_SEG) if com_voz < 1.5 * BLOCOS_POR_SEG else 0)
            if silencio >= limite or len(frase) >= max_seg * BLOCOS_POR_SEG:
                if com_voz < 8:  # menos de 0,4 s de voz: tosse, estalo
                    frase, seguidos, silencio, com_voz = [], 0, 0, 0
                    antes.clear()
                    continue
                return b"".join(frase)
        return None

    # ---------------- interromper falando ----------------
    def marcar_som(self) -> None:
        """O som dela começou a sair agora (antes disso ela ainda está baixando a voz)."""
        if self._som_desde is None:
            self._som_desde = time.time()

    def comecar_vigia(self) -> None:
        """Chame quando ela começa a falar: se você falar por cima, interrompeu = True."""
        self.limpar()
        self.interrompeu, self.inicio_frase = False, []
        self._som_desde = None
        self._vigiando.set()
        self._vigia = threading.Thread(target=self._vigiar, daemon=True)
        self._vigia.start()

    def parar_vigia(self) -> None:
        self._vigiando.clear()
        if self._vigia:
            self._vigia.join(timeout=1)
            self._vigia = None

    def _vigiar(self) -> None:
        fator = _num("ASSISTENTE_INTERROMPER", 2.5, 1.2, 20)
        antes = collections.deque(maxlen=12)
        eco, seguidos = 0.0, 0
        while self._vigiando.is_set() and self.ativo:
            try:
                dados, nivel = self.fila.get(timeout=0.2)
            except queue.Empty:
                continue
            antes.append(dados)
            if self._som_desde is None or time.time() - self._som_desde < 0.8:
                eco = max(eco * 0.9, nivel)  # primeiro aprende o volume do eco da voz dela
                continue
            limiar = max(self.limiar(), eco * fator)
            if nivel > limiar:
                seguidos += 1
                if seguidos >= 6:  # ~300 ms de voz alta: é você falando
                    self.inicio_frase = list(antes)
                    self.interrompeu = True
                    return
            else:
                seguidos = max(0, seguidos - 1)
                eco = 0.995 * eco + 0.005 * nivel  # o eco muda devagar


# ---------------- fone e eco ----------------
_fone_cache = (0.0, False)


def tem_fone() -> bool:
    """Fone com fio ou Bluetooth conectado? (pergunta ao Android a cada 30 s no máximo)"""
    global _fone_cache
    quando, valor = _fone_cache
    if time.time() - quando < 30:
        return valor
    try:
        r = subprocess.run(["termux-audio-info"], capture_output=True, text=True, timeout=10)
        d = json.loads(r.stdout or "{}")
        valor = bool(d.get("WIREDHEADSET_IS_CONNECTED") or d.get("BLUETOOTH_A2DP_IS_ON"))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        valor = False
    _fone_cache = (time.time(), valor)
    return valor


def interromper_por_voz() -> bool:
    """No alto-falante o microfone ouve a voz dela e ela se corta sozinha: só liga com fone.
    ASSISTENTE_INTERROMPER_VOZ=1 liga sempre, =0 desliga sempre, sem nada = automático."""
    modo = os.getenv("ASSISTENTE_INTERROMPER_VOZ", "").strip()
    if modo in ("0", "1"):
        return modo == "1"
    return tem_fone()


def _palavras(t: str) -> list[str]:
    t = unicodedata.normalize("NFD", t.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return [p for p in "".join(c if c.isalnum() else " " for c in t).split() if p]


def eh_eco(ouvido: str, falado_por_ela: str) -> bool:
    """O que o microfone pegou é a própria voz dela? (a maioria das palavras está na fala dela)"""
    ouv, dela = _palavras(ouvido), set(_palavras(falado_por_ela))
    if not ouv or not dela:
        return False
    iguais = sum(1 for p in ouv if p in dela or difflib.get_close_matches(p, dela, 1, 0.8))
    return iguais / len(ouv) >= 0.6


# ---------------- transcrever ----------------
PEDIDO = ("Transcreva exatamente o que a pessoa falou neste áudio, em português do Brasil, com pontuação. "
          "Responda só com a transcrição, sem comentários. Se não houver fala clara (só barulho, TV, música), "
          "responda apenas: [vazio]")
# Para ela entender como uma pessoa entende: nomes e gírias que ele usa + o assunto da conversa.
# O assistente atualiza CONTEXTO a cada fala.
VOCABULARIO = ["Tanya", "Comandante", "Termux", "Nobrion", "Atacadão", "Araguaína", "Fellipe", "Groq", "Gemini",
               "Claude", "WhatsApp", "zap", "Insta", "Kali", "nmap", "Drive", "Obsidian", "APK", "Fish"]
CONTEXTO = ""


def _pedido_com_contexto() -> str:
    extra = os.getenv("ASSISTENTE_PALAVRAS", "")  # palavras suas, separadas por vírgula
    palavras = VOCABULARIO + [p.strip() for p in extra.split(",") if p.strip()]
    texto = PEDIDO + ("\nO falante é brasileiro, fala rápido e informal, com gírias; pode ter sotaque regional. "
                      "Escreva o que ele quis dizer com as palavras certas (sem inventar), mantendo as gírias. "
                      "Nomes e palavras que ele costuma usar: " + ", ".join(palavras[:60]) + ".")
    if CONTEXTO:
        texto += "\nA conversa até agora (use só para entender nomes e o assunto; transcreva SÓ o áudio):\n" + CONTEXTO[-700:]
    return texto


def aumentar(pcm: bytes) -> bytes:
    """O som do celular vem muito baixo: aumenta até um volume bom para o Gemini entender."""
    a = array.array("h", pcm[:len(pcm) - len(pcm) % 2])
    pico = max((abs(x) for x in a), default=0)
    if pico < 1:
        return pcm
    ganho = min(20000 / pico, 60.0)
    if ganho <= 1.2:
        return pcm
    return array.array("h", (max(-32767, min(32767, int(x * ganho))) for x in a)).tobytes()


def para_wav(pcm: bytes) -> bytes:
    pcm = aumentar(pcm)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(TAXA)
        w.writeframes(pcm)
    return buf.getvalue()


_cliente_http = None
_melhor: tuple | None = None  # (modelo, jeito) que funcionou: tenta ele primeiro


def cliente():
    """Conexão que fica aberta entre um pedido e outro (economiza tempo a cada fala)."""
    global _cliente_http
    import httpx

    if _cliente_http is None:
        _cliente_http = httpx.Client(timeout=60, http2=False)
    return _cliente_http


def comprimir(pcm: bytes) -> tuple[bytes, str]:
    """Áudio pequeno sobe rápido pela internet do celular: Opus (~15x menor que WAV)."""
    pcm = aumentar(pcm)
    if shutil.which("ffmpeg"):
        try:
            r = subprocess.run(
                ["ffmpeg", "-loglevel", "error", "-f", "s16le", "-ar", str(TAXA), "-ac", "1", "-i", "pipe:0",
                 "-c:a", "libopus", "-b:a", "24k", "-application", "voip", "-f", "ogg", "pipe:1"],
                input=pcm, capture_output=True, timeout=20,
            )
            if r.returncode == 0 and len(r.stdout) > 100:
                return r.stdout, "audio/ogg"
        except (OSError, subprocess.TimeoutExpired):
            pass
    return para_wav(pcm), "audio/wav"


def _pedir_transcricao(modelo: str, jeito: str, chave: str, b64: str, mime: str):
    if jeito == "generate":
        r = cliente().post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent",
            headers={"x-goog-api-key": chave},
            json={"contents": [{"role": "user", "parts": [
                    {"inline_data": {"mime_type": mime, "data": b64}}, {"text": _pedido_com_contexto()}]}],
                  "generationConfig": {"temperature": 0}},
        )
        if r.status_code != 200:
            return None, f"{r.status_code}: {r.text[:200]}"
        partes = (r.json().get("candidates") or [{}])[0].get("content", {}).get("parts", [])
        return "".join(p.get("text", "") for p in partes), ""
    r = cliente().post(
        "https://generativelanguage.googleapis.com/v1beta/interactions",
        headers={"x-goog-api-key": chave, "Api-Revision": "2026-05-20"},
        json={"model": modelo, "store": False, "input": [{"type": "user_input", "content": [
            {"type": "audio", "data": b64, "mime_type": mime}, {"type": "text", "text": _pedido_com_contexto()}]}]},
    )
    if r.status_code != 200:
        return None, f"{r.status_code}: {r.text[:200]}"
    return "".join(
        c.get("text", "")
        for s in r.json().get("steps", []) if s.get("type") == "model_output"
        for c in s.get("content", []) if c.get("type") == "text"), ""


_ogg_ok = True
_gemini_ouvido_pausa = 0.0  # o Google bateu o limite: o Whisper do Groq ouve até essa hora


def transcrever(pcm: bytes, modelos: list[str], groq_primeiro: bool = False) -> str | None:
    """Texto do que você falou; '' se não teve fala; None se o Gemini falhou.
    groq_primeiro: enquanto ela dorme (esperando o nome), usa o Whisper do Groq e poupa a cota do Gemini."""
    global _melhor, _ogg_ok, _gemini_ouvido_pausa
    import httpx

    chave = os.getenv("GEMINI_API_KEY", "").strip()
    dados, mime = comprimir(pcm) if _ogg_ok else (para_wav(aumentar(pcm)), "audio/wav")
    if groq_primeiro or not chave or time.time() < _gemini_ouvido_pausa:
        texto = transcrever_groq(dados, mime)
        if texto is not None:
            return texto
    if not chave:
        print("  [ouvido] falta GEMINI_API_KEY (ou GROQ_API_KEY) para transcrever")
        return None
    if time.time() < _gemini_ouvido_pausa:
        return None
    b64 = base64.b64encode(dados).decode()
    # o modelo leve transcreve igual e responde mais rápido
    rapido = os.getenv("ASSISTENTE_OUVIDO_MODELO", "gemini-3.5-flash-lite").strip()
    tentativas = [(m, j) for m in dict.fromkeys([rapido] + list(modelos)) for j in ("generate", "interactions")]
    if _melhor in tentativas:
        tentativas.remove(_melhor)
        tentativas.insert(0, _melhor)
    erros = []
    for modelo, jeito in tentativas:
        try:
            texto, erro = _pedir_transcricao(modelo, jeito, chave, b64, mime)
        except httpx.HTTPError as e:
            print(f"  [ouvido Gemini] sem conexão: {e}")
            return None
        if texto is not None:
            _melhor = (modelo, jeito)
            texto = texto.strip().strip('"').strip()
            return "" if "[vazio]" in texto.lower() else texto
        erros.append(f"{modelo}/{jeito} {erro}")
    if mime == "audio/ogg" and all(" 400" in e or ": 400" in e for e in erros):
        _ogg_ok = False  # o Gemini não aceitou o áudio comprimido: tenta em WAV
        return transcrever(pcm, modelos)
    if erros and all(" 429" in e or ": 429" in e for e in erros):
        _gemini_ouvido_pausa = time.time() + 3600  # cota do Google acabou: 1 h só com o Groq
    texto = transcrever_groq(dados, mime)  # Gemini no limite: o Whisper do Groq (grátis) ouve
    if texto is not None:
        return texto
    print("  [ouvido Gemini] falhou: " + " | ".join(erros)[:600])
    return None


def transcrever_groq(dados: bytes, mime: str) -> str | None:
    chave = os.getenv("GROQ_API_KEY", "").strip()
    if not chave:
        return None
    import httpx

    nome = "fala.ogg" if mime == "audio/ogg" else "fala.wav"
    try:
        r = cliente().post("https://api.groq.com/openai/v1/audio/transcriptions",
                           headers={"Authorization": f"Bearer {chave}"},
                           files={"file": (nome, dados, mime)},
                           data={"model": "whisper-large-v3", "language": "pt", "response_format": "json",
                                 "temperature": "0",
                                 # o Whisper usa isto como "o que veio antes": acerta nomes e o assunto
                                 "prompt": (", ".join(VOCABULARIO) + ". " + CONTEXTO[-300:])[-800:]})
    except httpx.HTTPError as e:
        print(f"  [ouvido Groq] sem conexão: {e}")
        return None
    if r.status_code != 200:
        print(f"  [ouvido Groq] {r.status_code}: {r.text[:150]}")
        return None
    return (r.json().get("text") or "").strip()


def testar(modelos: list[str]) -> None:
    """tanya --testar-microfone : mostra o volume ao vivo e transcreve uma frase."""
    mic = Microfone()
    if not mic.iniciar():
        return
    try:
        print(f"  Limiar para começar a ouvir: {int(mic.limiar())}")
        print("  Fale alguma coisa nos próximos 6 segundos (as barras mostram o volume):")
        fim = time.time() + 6
        while time.time() < fim:
            try:
                _, nivel = mic.fila.get(timeout=0.5)
            except queue.Empty:
                print("  (sem som chegando)")
                continue
            barra = "#" * min(int(nivel / 5), 50)
            marca = " <- voz" if nivel > mic.limiar() else ""
            print(f"  {int(nivel):5d} {barra}{marca}")
        print("\n  Agora fale uma frase e fique em silêncio no final (até 15 s):")
        mic.limpar()
        threading.Timer(15, lambda: setattr(mic, "ativo", False)).start()
        pcm = mic.ouvir_frase()
        if not pcm:
            print("  Não percebi voz. Tente:  ASSISTENTE_SENSIBILIDADE=2 tanya --testar-microfone")
        if pcm:
            print(f"  [gravei {len(pcm) / (TAXA * 2):.1f} s] transcrevendo...")
            print(f"  Você disse: {transcrever(pcm, modelos)!r}")
    finally:
        mic.parar()
