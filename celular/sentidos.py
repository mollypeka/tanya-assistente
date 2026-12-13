"""Os "sentidos" da Nexo-Chan: ela percebe o que acontece no celular e reage sozinha.

Percebe (pelo Termux:API, sem root):
- notificacao  : chegou notificação nova (app e título; o texto da mensagem só se você liberar)
- musica       : começou a tocar outra música (Spotify, YouTube Music, Deezer...)
- copiou       : você copiou um texto
- bateria      : bateria baixa, começou ou parou de carregar
- erro_bash    : um comando que você rodou no Termux deu erro (precisa do gancho no ~/.bashrc)
- comando      : você rodou algo marcante no Termux (git push, pip install, python...)
- sacudiu      : você sacudiu o celular
- ocioso       : faz tempo que você não fala com ela
- madrugada    : você está acordado de madrugada

Ajustes (~/.bashrc):
  ASSISTENTE_SENTIDOS=0              desliga tudo
  ASSISTENTE_SENTIR_NOTIF_TEXTO=1    deixa ela ler o TEXTO das notificações (vai para o Gemini)
  ASSISTENTE_SACUDIR=0               não usa o sensor de movimento
  ASSISTENTE_LER_MENSAGENS=0         não lê as mensagens (WhatsApp, Telegram, SMS...) em voz alta
"""

import json
import os
import queue
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

LOG_BASH = Path.home() / ".tanya-bash.log"
APPS_MUSICA = ("com.spotify.music", "com.google.android.apps.youtube.music", "deezer.android.app",
               "com.soundcloud.android", "com.amazon.mp3", "com.apple.android.music")
APPS_IGNORAR = ("com.termux", "com.termux.api", "com.termux.gui", "android", "com.android.systemui")
NOMES_APPS = {"com.whatsapp": "WhatsApp", "com.whatsapp.w4b": "WhatsApp Business",
              "com.instagram.android": "Instagram", "org.telegram.messenger": "Telegram",
              "com.google.android.gm": "Gmail", "com.discord": "Discord", "com.zhiliaoapp.musically": "TikTok",
              "com.google.android.youtube": "YouTube", "com.mercadolibre": "Mercado Livre",
              "com.shopee.br": "Shopee", "com.nu.production": "Nubank", "com.facebook.orca": "Messenger"}
# apps de conversa: ela lê a mensagem e dá palpite (ASSISTENTE_LER_MENSAGENS=0 desliga)
APPS_MENSAGEM = {"com.whatsapp", "com.whatsapp.w4b", "org.telegram.messenger", "org.thunderdog.challegram",
                 "com.instagram.android", "com.facebook.orca", "com.discord", "com.google.android.apps.messaging",
                 "com.samsung.android.messaging", "com.android.mms", "com.google.android.gm", "com.microsoft.teams",
                 "com.snapchat.android", "jp.naver.line.android"}
NOMES_APPS.update({"com.google.android.apps.messaging": "SMS", "com.samsung.android.messaging": "SMS",
                   "com.android.mms": "SMS", "org.thunderdog.challegram": "Telegram",
                   "com.microsoft.teams": "Teams", "jp.naver.line.android": "LINE", "com.snapchat.android": "Snapchat"})
_RESUMO = re.compile(r"^\d+\s+(novas\s+)?mensage|^\d+ new messages|mensagens de \d+ conversas|checking for new", re.I)
_CODIGO = re.compile(r"c[oó]digo|code\b|senha|password|\botp\b|token|verifica[cç][aã]o|\bpin\b", re.I)
COMANDOS_MARCANTES = ("git push", "git commit", "pip install", "pkg install", "npm install", "python",
                      "rm -rf", "sudo", "ssh ", "apt upgrade", "pkg upgrade")


def _json(cmd: list, tempo: int = 20):
    if not shutil.which(cmd[0]):
        return None
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=tempo)
        return json.loads(r.stdout) if r.stdout.strip() else None
    except (subprocess.TimeoutExpired, ValueError, OSError):
        return None


def _texto(cmd: list, tempo: int = 10) -> str | None:
    if not shutil.which(cmd[0]):
        return None
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=tempo).stdout
    except (subprocess.TimeoutExpired, OSError):
        return None


GANCHO_BASH = r'''
# >>> tanya-sentidos (a Nexo-Chan percebe erros nos seus comandos) >>>
__tanya_hook() { local c=$?; local cmd; cmd=$(HISTTIMEFORMAT= history 1 | sed 's/^ *[0-9]* *//'); \
  [ -n "$cmd" ] && printf '%s\t%s\t%s\n' "$(date +%s)" "$c" "$cmd" >> ~/.tanya-bash.log; return $c; }
case "$PROMPT_COMMAND" in *__tanya_hook*) ;; *) PROMPT_COMMAND="__tanya_hook${PROMPT_COMMAND:+;$PROMPT_COMMAND}";; esac
# <<< tanya-sentidos <<<
'''


class Sentidos:
    def __init__(self):
        self.eventos: queue.Queue = queue.Queue()
        self.ultima_conversa = time.time()  # o assistente atualiza quando você fala com ela
        self._fim = threading.Event()
        self._vistas: set = set()
        self._musica = None
        self._copiado = None
        self._carregando = None
        self._avisou_bateria = False
        self._avisou_ocioso = False
        self._pos_bash = LOG_BASH.stat().st_size if LOG_BASH.exists() else 0

    def emitir(self, tipo: str, **dados) -> None:
        self.eventos.put((tipo, dados))

    def iniciar(self) -> bool:
        if os.getenv("ASSISTENTE_SENTIDOS", "1").strip() == "0":
            return False
        for alvo, intervalo in ((self._notificacoes, 15), (self._area_transferencia, 4), (self._bateria, 60),
                                (self._bash, 2), (self._ocioso, 30), (self._imagens, 5)):
            threading.Thread(target=self._repetir, args=(alvo, intervalo), daemon=True).start()
        if os.getenv("ASSISTENTE_SACUDIR", "1").strip() != "0" and shutil.which("termux-sensor"):
            threading.Thread(target=self._sacudir, daemon=True).start()
        hora = time.localtime().tm_hour
        if 0 <= hora < 5:
            self.emitir("madrugada", hora=hora)
        return True

    def parar(self) -> None:
        self._fim.set()
        if getattr(self, "_sensor", None):
            self._sensor.kill()
            subprocess.run(["termux-sensor", "-c"], capture_output=True, timeout=10)

    def _repetir(self, alvo, intervalo: float) -> None:
        primeira = True
        while not self._fim.is_set():
            try:
                alvo(primeira)
            except Exception as e:  # um sentido com problema não derruba os outros
                print(f"  [sentidos] {alvo.__name__}: {e}")
            primeira = False
            self._fim.wait(intervalo)

    # ---------------- cada sentido ----------------
    def _notificacoes(self, primeira: bool) -> None:
        lista = _json(["termux-notification-list"], 30)
        if not isinstance(lista, list):
            if not getattr(self, "_avisou_notif", False):
                self._avisou_notif = True
                print("  [sentidos] não consigo ler as notificações (Zap, Insta...). Libere em: Ajustes do Android >"
                      " Notificações > Acesso a notificações > Termux. Depois rode a Tanya de novo.")
            return
        if getattr(self, "_avisou_notif", False) and primeira is False and not getattr(self, "_notif_ok", False):
            print("  [sentidos] agora estou lendo as notificações.")
        self._notif_ok = True
        texto_ok = os.getenv("ASSISTENTE_SENTIR_NOTIF_TEXTO", "0").strip() == "1"
        for n in lista:
            pacote = n.get("packageName", "")
            chave = (n.get("key") or n.get("id"), n.get("when"), n.get("title"))
            if pacote in APPS_MUSICA:
                titulo = f"{n.get('title', '')} - {n.get('content', '')}".strip(" -")
                if titulo and titulo != self._musica:
                    if self._musica is not None:
                        self.emitir("musica", titulo=titulo)
                    self._musica = titulo
                continue
            if chave in self._vistas or pacote in APPS_IGNORAR or n.get("ongoing"):
                continue
            self._vistas.add(chave)
            conteudo = str(n.get("content", "") or "")
            if pacote in APPS_MENSAGEM and _RESUMO.search(conteudo):
                continue  # "3 novas mensagens": as mensagens de verdade vêm em notificações próprias
            if pacote in APPS_MENSAGEM and _CODIGO.search(conteudo):
                # código de verificação / senha: não lê em voz alta nem manda para a IA
                if not primeira:
                    self.emitir("notificacao", app=NOMES_APPS.get(pacote, pacote.split(".")[-1]),
                                titulo=f"{n.get('title') or ''} (código de verificação, não li)"[:80], texto="")
                continue
            if (not primeira and pacote in APPS_MENSAGEM and conteudo and not _RESUMO.search(conteudo)
                    and os.getenv("ASSISTENTE_LER_MENSAGENS", "1").strip() != "0"):
                self.emitir("mensagem", app=NOMES_APPS.get(pacote, pacote.split(".")[-1]),
                            titulo=str(n.get("title") or "")[:80], texto=conteudo[:600])
                continue
            if not primeira and n.get("title"):
                self.emitir("notificacao", app=NOMES_APPS.get(pacote, pacote.split(".")[-1]),
                            titulo=str(n.get("title"))[:60],
                            texto=str(n.get("content", ""))[:160] if texto_ok else "")

    def _area_transferencia(self, primeira: bool) -> None:
        atual = _texto(["termux-clipboard-get"])
        if atual is None:
            return
        atual = atual.strip()
        comando = re.match(r"^\s*(unzip|pkill|pkg|apt|pip|echo|sed|termux-|cd |tanya|git|curl|wget|python|bash|export|source)", atual or "") \
            or "&&" in (atual or "")
        if not primeira and atual and atual != self._copiado and not comando:
            self.emitir("copiou", texto=atual[:300])
        self._copiado = atual

    def _bateria(self, primeira: bool) -> None:
        b = _json(["termux-battery-status"])
        if not isinstance(b, dict):
            return
        pct, carregando = int(b.get("percentage", 100)), b.get("status") in ("CHARGING", "FULL")
        if self._carregando is not None and carregando != self._carregando:
            self.emitir("bateria", situacao="carregando" if carregando else "tirou_da_tomada", pct=pct)
        self._carregando = carregando
        if pct <= 15 and not carregando and not self._avisou_bateria:
            self._avisou_bateria = True
            self.emitir("bateria", situacao="baixa", pct=pct)
        if pct > 25:
            self._avisou_bateria = False

    def _bash(self, primeira: bool) -> None:
        if not LOG_BASH.exists():
            return
        tamanho = LOG_BASH.stat().st_size
        if tamanho < self._pos_bash:
            self._pos_bash = 0
        if tamanho == self._pos_bash:
            return
        with open(LOG_BASH, encoding="utf-8", errors="replace") as f:
            f.seek(self._pos_bash)
            novas = f.read().splitlines()
            self._pos_bash = f.tell()
        for linha in novas[-5:]:
            partes = linha.split("\t", 2)
            if len(partes) != 3:
                continue
            _, codigo, cmd = partes
            if cmd.strip().split(" ")[0] in ("tanya", "clear", "ls", "cd", "exit"):
                continue
            if codigo not in ("0", "130"):  # 130 = você apertou Ctrl+C
                self.emitir("erro_bash", comando=cmd[:120], codigo=codigo)
            elif any(cmd.strip().startswith(m) for m in COMANDOS_MARCANTES):
                self.emitir("comando", comando=cmd[:120])

    def _imagens(self, primeira: bool) -> None:
        """Print novo (de qualquer app) e, se liberado, imagem nova no WhatsApp."""
        import visao
        if primeira:
            self._visto_imagem = time.time()
            return
        fontes = [f for f, var, padrao in (("print", "ASSISTENTE_VER_PRINTS", "1"), ("zap", "ASSISTENTE_VER_ZAP", "0"))
                  if os.getenv(var, padrao).strip() != "0"]
        for fonte in fontes:
            novas = visao.imagens(fonte, desde=self._visto_imagem)
            if novas:
                self.emitir("imagem", fonte=fonte, arquivo=str(novas[0]))
        self._visto_imagem = time.time()

    def _ocioso(self, primeira: bool) -> None:
        parado = time.time() - self.ultima_conversa
        if parado > 15 * 60 and not self._avisou_ocioso:
            self._avisou_ocioso = True
            self.emitir("ocioso", minutos=int(parado // 60))
        elif parado < 60:
            self._avisou_ocioso = False

    def _sacudir(self) -> None:
        """Lê o acelerômetro e avisa quando o celular é sacudido com força."""
        try:
            self._sensor = subprocess.Popen(["termux-sensor", "-s", "accelerometer", "-d", "150"],
                                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        except OSError:
            return
        buffer, nivel, ultimo = "", 0, 0.0
        for linha in self._sensor.stdout:
            if self._fim.is_set():
                return
            buffer += linha
            nivel += linha.count("{") - linha.count("}")
            if nivel > 0 or not buffer.strip():
                continue
            try:
                dados = json.loads(buffer)
            except ValueError:
                dados = {}
            buffer = ""
            for sensor in dados.values():
                v = sensor.get("values", []) if isinstance(sensor, dict) else []
                if len(v) >= 3:
                    forca = (v[0] ** 2 + v[1] ** 2 + v[2] ** 2) ** 0.5
                    if forca > 28 and time.time() - ultimo > 8:  # parado ~9.8; sacudida forte > 28
                        ultimo = time.time()
                        self.emitir("sacudiu", forca=round(forca))


def instalar_gancho_bash() -> bool:
    """Põe no ~/.bashrc o gancho que avisa a Nexo-Chan quando um comando dá erro."""
    bashrc = Path.home() / ".bashrc"
    atual = bashrc.read_text(encoding="utf-8") if bashrc.exists() else ""
    if "tanya-sentidos" in atual:
        return False
    with open(bashrc, "a", encoding="utf-8") as f:
        f.write(GANCHO_BASH)
    return True


# ---------------- o que ela faz com cada coisa ----------------
# tipo -> (animação, frase pronta caso o cérebro não responda)
REACOES = {
    "notificacao": ("notificacao", "Chegou coisa no {app}. {titulo}."),
    "mensagem": ("notificacao", "Mensagem no {app}, de {titulo}: {texto}"),
    "musica": ("eu_gosto", "Hmm, {titulo}. Até que presta."),
    "copiou": ("curiosa", "Copiou o quê aí? Deixa eu ver..."),
    "erro_bash": ("negar", "Erro no Termux. Nada grave... acho."),
    "comando": ("verificando", "Vou ficar de olho nisso aí."),
    "sacudiu": ("tonta", "Ei! Para de me sacudir, idiota!"),
    "ocioso": ("sonolenta", "Tá aí ainda? Vou tirar um cochilo."),
    "madrugada": ("sonolenta", "Madrugada e você acordado. Vai dormir, Fábio."),
    "imagem": ("curiosa", "Deixa eu ver isso aí..."),
    "bateria_baixa": ("surpresa", "Bateria em {pct}%. Põe pra carregar antes que eu morra."),
    "bateria_carregando": ("contente", "Ahh, energia. Obrigada."),
    "bateria_tirou_da_tomada": ("entediada", "Tirou da tomada. Tá bom."),
}


def descrever(tipo: str, dados: dict) -> tuple[str, str, str]:
    """(animação, frase pronta, descrição do evento para o cérebro)."""
    chave = f"bateria_{dados.get('situacao')}" if tipo == "bateria" else tipo
    cara, frase = REACOES.get(chave, ("curiosa", "Hm?"))
    try:
        frase = frase.format(**dados)
    except (KeyError, IndexError):
        pass
    desc = {
        "notificacao": lambda: f"chegou uma notificação do {dados.get('app')}: {dados.get('titulo')}"
                               + (f" - {dados.get('texto')}" if dados.get("texto") else ""),
        "mensagem": lambda: f"chegou mensagem no {dados.get('app')} de {dados.get('titulo')}: \"{dados.get('texto')}\"",
        "musica": lambda: f"ele começou a ouvir a música {dados.get('titulo')}",
        "copiou": lambda: f"ele copiou este texto: {dados.get('texto')}",
        "erro_bash": lambda: f"o comando '{dados.get('comando')}' que ele rodou no Termux deu erro (código {dados.get('codigo')})",
        "comando": lambda: f"ele rodou no Termux: {dados.get('comando')}",
        "sacudiu": lambda: "ele sacudiu o celular com força",
        "ocioso": lambda: f"ele está há {dados.get('minutos')} minutos sem falar com você",
        "madrugada": lambda: f"são {dados.get('hora')} da madrugada e ele está acordado",
        "imagem": lambda: f"ele {'tirou um print da tela' if dados.get('fonte') == 'print' else 'recebeu uma imagem no WhatsApp'}",
        "bateria": lambda: f"bateria: {dados.get('situacao')} ({dados.get('pct')}%)",
    }.get(tipo, lambda: tipo)()
    return cara, frase, desc
