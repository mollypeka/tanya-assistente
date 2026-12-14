"""A Tanya flutuando na tela do celular (app Termux:GUI), estilo assistente de desktop.

- Fica por cima dos outros apps, anda sozinha pela parte de baixo da tela de vez em quando.
- Muda de cara: parada (pisca), ouvindo, pensando, falando (mexe a boca), irritada, feliz, susto.
- Você pode ARRASTAR ela com o dedo. Um TOQUE rápido nela chama ao_tocar() (ex.: calar a boca dela).

Precisa: app Termux:GUI (F-Droid) com permissão "Sobrepor a outros apps", e  pip install termuxgui
Troque o visual colocando seus próprios PNG (mesmos nomes) na pasta sprites/.

Ajustes opcionais (~/.bashrc):
  ASSISTENTE_AVATAR=0              não mostra a personagem
  ASSISTENTE_AVATAR_TAMANHO=1.0    tamanho (0.5 a 3)
  ASSISTENTE_AVATAR_PASSEAR=1      0 = ela fica parada onde você deixou

Desenhos: um PNG por cara (feliz.png) ou uma animação numerada (feliz_0.png, feliz_1.png, ...).
Básicos: parada, falando, ouvindo, pensando, susto, andando (+ piscando, opcional).
Reações: usando_celular, notificacao, carinho.
Humores (cada um com <humor>_falando): irritada, brava, debochada, entediada, envergonhada, triste,
sonolenta, confusa, surpresa, curiosa, tonta, desgostosa, orgulhosa, feliz, contente.
"""

import os
import random
import re
import threading
import time
from pathlib import Path

PASTA_SPRITES = Path(__file__).resolve().parent / "sprites"
FPS = 8

# humor que o cérebro escreve em <humor>...</humor>  ->  cara na tela (a ordem importa)
HUMORES = {
    "irritada": r"irrit|raiva|brav|paci[eê]ncia|impaci|estress|ofendid|furios",
    "debochada": r"deboch|ironi|sarcas|zoa|provoc|convencid|marot|sacan",
    "entediada": r"t[eé]dio|entedia|enjoad|sem gra[cç]a|desinteress",
    "envergonhada": r"vergonh|sem jeito|corad|t[ií]mid|constrang",
    "triste": r"trist|preocupad|desanimad|magoad|chatead|abatid",
    "sonolenta": r"sono|cansad|exaust|dormir",
    "confusa": r"confus|d[uú]vida|perdid|intrigad",
    "surpresa": r"surpres|choc|espant|assust",
    "curiosa": r"curios|interessad|investig",
    "tonta": r"tont|zonz|b[eê]bad",
    "desgostosa": r"nojo|desgost|enojad",
    "orgulhosa": r"orgulh|confiant|vitori|metid",
    "feliz": r"feliz|animad|alegr|divert|empolg|rindo|curtindo",
    "contente": r"content|satisf|tranquil|de boa|calm|grata",
}


def humor_do_texto(texto: str) -> str:
    t = texto.lower()
    for nome, padrao in HUMORES.items():
        if re.search(padrao, t):
            return nome
    return "normal"


class Avatar:
    def __init__(self):
        self.ativo = False
        self.ao_tocar = None           # função chamada num toque rápido
        self.ao_digitar = None         # função(texto) quando você escreve na caixinha (toque longo nela)
        self.ao_ligar_tela = None      # função() quando a tela do celular acende
        self._balao_ate = 0.0
        self._caixa = None             # janelinha de digitar (Activity, EditText, Button)
        self._emote_em = time.time() + random.uniform(40, 90)
        self._estado = "parada"        # parada | ouvindo | pensando | falando
        self._humor = "normal"         # normal | irritada | feliz
        self._reacao, self._reacao_ate = None, 0.0
        self._fim = threading.Event()
        self._sprites: dict[str, list[bytes]] = {}  # nome -> quadros da animação
        self._mostrado = None
        self.x = self.y = 0
        self.w = self.h = 0
        self.tela_w, self.tela_h = 1080, 2200
        self._arrastando = False
        self._toque = None             # (x_dedo, y_dedo, x_janela, y_janela, quando)
        self._parado_ate = 0.0         # depois de arrastar, ela não passeia por um tempo
        self._destino = None
        self._proximo_passeio = time.time() + random.uniform(15, 40)
        self._piscar_em = time.time() + random.uniform(2, 5)
        self._lock = threading.Lock()

    # ---------------- controle (chamado pelo assistente) ----------------
    def estado(self, nome: str) -> None:
        self._estado = nome

    def humor(self, texto_ou_nome: str) -> None:
        self._humor = texto_ou_nome if texto_ou_nome in HUMORES or texto_ou_nome == "normal" \
            else humor_do_texto(texto_ou_nome)

    def reagir(self, nome: str = "susto", segundos: float = 1.2) -> None:
        self._reacao, self._reacao_ate = nome, time.time() + segundos

    def dizer(self, texto: str, segundos: float = 6.0) -> None:
        """Mostra um balão de fala em cima dela (sem som)."""
        if not self.ativo or not texto:
            return
        texto = texto if len(texto) <= 90 else texto[:87] + "..."
        with self._lock:
            self._balao.settext(f" {texto} ")
            self._balao.setvisibility(2)
        self._balao_ate = time.time() + segundos

    def esconder(self, sim: bool = True) -> None:
        if self.ativo:
            with self._lock:
                self._img.setvisibility(0 if sim else 2)

    # ---------------- ligar / desligar ----------------
    def iniciar(self) -> bool:
        if os.getenv("ASSISTENTE_AVATAR", "1").strip() == "0":
            return False
        try:
            import termuxgui as tg
        except ImportError:
            print("  [avatar] falta a biblioteca: pip install termuxgui  (e o app Termux:GUI do F-Droid)")
            return False
        # "feliz_0.png, feliz_1.png..." viram a animação "feliz"; "feliz.png" sozinho é um quadro só
        partes: dict[str, list] = {}
        for arq in PASTA_SPRITES.glob("*.png"):
            m = re.fullmatch(r"(.+)_(\d+)", arq.stem)
            nome, ordem = (m.group(1), int(m.group(2))) if m else (arq.stem, -1)
            partes.setdefault(nome, []).append((ordem, arq.read_bytes()))
        self._sprites = {n: [b for _, b in sorted(q, key=lambda x: x[0])] for n, q in partes.items()}
        if "parada" not in self._sprites:
            print(f"  [avatar] não achei os desenhos em {PASTA_SPRITES}")
            return False
        try:
            self._c = tg.Connection()
            self._a = tg.Activity(self._c, overlay=True)
            raiz = tg.FrameLayout(self._a)
            raiz.setbackgroundcolor(0x00000000)
            self._img = tg.ImageView(self._a, raiz)
            self._balao = tg.TextView(self._a, "", raiz)  # balão de fala por cima do desenho
            self._balao.settextsize(13)
            self._balao.settextcolor(0xFF101014)
            self._balao.setbackgroundcolor(0xF2FFFFFF)
            self._balao.setmargin(6)
            self._balao.setvisibility(0)
            escala = min(max(float(os.getenv("ASSISTENTE_AVATAR_TAMANHO", "1") or 1), 0.5), 3.0)
            png = self._sprites["parada"][0]  # tamanho do desenho (lido do cabeçalho do PNG)
            largura, altura = int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")
            self.w, self.h = int(largura * escala), int(altura * escala)
            self._img.setdimensions(self.w, self.h, px=True)
            try:
                conf = self._a.getconfiguration()
                dens = float(conf.get("density", 2.75))
                self.tela_w = int(conf.get("screenwidth", 392) * dens)
                self.tela_h = int(conf.get("screenheight", 800) * dens)
            except Exception:
                pass
            self.x, self.y = self.tela_w - self.w - 20, self.tela_h - self.h - 160
            self._a.setposition(self.x, self.y)
            self._a.sendoverlayevents(True)
            self._mostrar("parada", 0)
        except Exception as e:
            print(f"  [avatar] não consegui abrir na tela: {e}")
            print("  [dica] Instale o Termux:GUI (F-Droid) e dê a ele a permissão 'Sobrepor a outros apps'.")
            return False
        self.ativo = True
        threading.Thread(target=self._laco, daemon=True).start()
        print("  [avatar] na tela. Arraste: muda de lugar. Toque: ela se cala. Toque longo: escrever pra ela.")
        return True

    def parar(self) -> None:
        if not self.ativo:
            return
        self.ativo = False
        self._fim.set()
        try:
            with self._lock:
                self._a.finish()
                self._c.close()
        except Exception:
            pass

    # ---------------- desenho ----------------
    def _mostrar(self, nome: str, agora: float) -> None:
        if nome not in self._sprites:
            nome = "parada"
        quadros = self._sprites[nome]
        i = int(agora * FPS) % len(quadros)
        if (nome, i) != self._mostrado:
            with self._lock:
                self._img.setimage(quadros[i])
            self._mostrado = (nome, i)

    def _mover(self, x: int, y: int) -> None:
        self.x = max(0, min(int(x), self.tela_w - self.w))
        self.y = max(0, min(int(y), self.tela_h - self.h))
        with self._lock:
            self._a.setposition(self.x, self.y)

    def _quadro(self, agora: float) -> str:
        if self._reacao and agora < self._reacao_ate:
            return self._reacao
        self._reacao = None
        h = self._humor
        tem = self._sprites.__contains__
        if self._estado == "falando":
            if h != "normal" and tem(f"{h}_falando"):
                if len(self._sprites[f"{h}_falando"]) > 1 or not tem(h):
                    return f"{h}_falando"  # já é animado
                return f"{h}_falando" if int(agora * 7) % 2 == 0 else h  # desenho parado: abre e fecha a boca
            return "falando"
        if self._estado == "ouvindo":
            return "ouvindo"
        if self._estado == "pensando":
            return "pensando"
        if self._destino is not None:
            return "andando"
        if h != "normal" and tem(h):
            return h
        if tem("piscando") and agora >= self._piscar_em:  # pisca de vez em quando
            if agora < self._piscar_em + 0.15:
                return "piscando"
            self._piscar_em = agora + random.uniform(2.5, 6)
        return "parada"

    def _passear(self, agora: float) -> None:
        if os.getenv("ASSISTENTE_AVATAR_PASSEAR", "1").strip() == "0":
            return
        if self._estado != "parada" or self._arrastando or agora < self._parado_ate:
            self._destino = None
            return
        if self._destino is None and agora >= self._proximo_passeio:
            # escolhe um canto qualquer da tela (evita o meio, para não atrapalhar)
            x = random.choice((random.randint(0, self.tela_w // 4), random.randint(self.tela_w // 2, self.tela_w - self.w)))
            y = random.randint(self.tela_h // 6, max(self.tela_h // 6, self.tela_h - self.h - 120))
            self._destino = (x, y)
        if self._destino is not None:
            tx, ty = self._destino
            dx, dy = tx - self.x, ty - self.y
            dist = (dx * dx + dy * dy) ** 0.5
            if dist <= 12:
                self._destino = None
                self._proximo_passeio = agora + random.uniform(25, 70)
            else:
                passo = min(14.0, max(4.0, dist / 10))  # desacelera ao chegar
                self._mover(self.x + dx / dist * passo, self.y + dy / dist * passo)
        elif agora >= self._emote_em and self._humor == "normal":
            # de vez em quando faz alguma coisinha sozinha
            self.reagir(random.choice(("curiosa", "orelhas", "entediada", "pensar_gesto", "contente", "paz")),
                        random.uniform(2.5, 4))
            self._emote_em = agora + random.uniform(45, 120)

    # ---------------- toque e arraste ----------------
    def _evento(self, ev) -> None:
        if ev.type == "screen_on":
            self.reagir("tchau", 3)
            if self.ao_ligar_tela:
                self.ao_ligar_tela()
            return
        if self._caixa and ev.type == "click" and getattr(ev, "id", None) == self._caixa[2].id:
            self._enviar_caixa()
            return
        if self._caixa and ev.type == "destroy" and getattr(ev, "aid", None) == self._caixa[0].aid:
            self._caixa = None
            return
        if ev.type != "overlayTouch":
            return
        v = ev.value or {}
        acao, dx, dy = v.get("action"), float(v.get("x", 0)), float(v.get("y", 0))
        if acao == "down":
            self._toque = (dx, dy, self.x, self.y, time.time())
            self._arrastando = False
        elif acao == "move" and self._toque:
            x0, y0, wx, wy, _ = self._toque
            if abs(dx - x0) + abs(dy - y0) > 25:
                self._arrastando = True
                self._destino = None
            if self._arrastando:
                self._mover(wx + dx - x0, wy + dy - y0)
        elif acao == "up" and self._toque:
            _, _, _, _, quando = self._toque
            if self._arrastando:
                self._parado_ate = time.time() + 120  # ficou onde você deixou
            elif time.time() - quando >= 0.8:  # toque longo: caixinha para escrever
                self._abrir_caixa()
            elif time.time() - quando < 0.5:
                self.reagir("susto", 0.8)
                if self.ao_tocar:
                    try:
                        self.ao_tocar()
                    except Exception:
                        pass
            self._toque, self._arrastando = None, False

    def _abrir_caixa(self) -> None:
        if self._caixa:
            return
        import termuxgui as tg

        try:
            with self._lock:
                a = tg.Activity(self._c, dialog=True)
                lin = tg.LinearLayout(a)
                tg.TextView(a, "Escreve pra mim:", lin)
                campo = tg.EditText(a, "", lin)
                botao = tg.Button(a, "Enviar", lin)
                botao.sendclickevent(True)
            self._caixa = (a, campo, botao)
            self.reagir("ok", 1.5)
        except Exception as e:
            print(f"  [avatar] não abri a caixa de texto: {e}")

    def _enviar_caixa(self) -> None:
        a, campo, _ = self._caixa
        try:
            with self._lock:
                texto = campo.gettext().strip()
                a.finish()
        except Exception:
            texto = ""
        self._caixa = None
        if texto and self.ao_digitar:
            self.ao_digitar(texto)

    def _laco(self) -> None:
        while not self._fim.is_set():
            agora = time.time()
            try:
                while True:
                    ev = self._c.checkevent()
                    if ev is None:
                        break
                    self._evento(ev)
                self._passear(agora)
                self._mostrar(self._quadro(agora), agora)
                if self._balao_ate and agora > self._balao_ate:
                    self._balao_ate = 0.0
                    with self._lock:
                        self._balao.setvisibility(0)
            except Exception as e:  # o app Termux:GUI fechou, por exemplo
                print(f"  [avatar] saiu da tela: {e}")
                self.ativo = False
                return
            time.sleep(1 / FPS)
