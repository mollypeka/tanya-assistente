"""Plano B do avatar: a personagem numa página local, para abrir numa janela pop-up do navegador.

Serve para o Termux da Play Store (que não aceita o Termux:GUI). A Tanya sobe um servidor só no
celular (127.0.0.1) e abre a página. No Samsung: Recentes > ícone do navegador > "Abrir em exibição
pop-up" e a janelinha fica por cima dos outros apps.

Na página: toque nela = ela se cala; caixa embaixo = escrever pra ela; balão = o que ela comenta.
Porta: ASSISTENTE_AVATAR_PORTA (padrão 8765).
"""

import json
import os
import re
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from avatar import PASTA_SPRITES, Avatar

PAGINA = """<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1">
<title>Tanya</title>
<style>
:root{--fundo:#0d0b10;--verde:#3cff96;--rosa:#fa2670;--texto:#f2f2f5}
*{box-sizing:border-box}
html,body{margin:0;height:100%;background:var(--fundo);color:var(--texto);font-family:system-ui,sans-serif;overflow:hidden}
#palco{position:absolute;inset:0 0 56px 0}
#nexo{position:absolute;width:min(70vw,240px);image-rendering:auto;transition:left 2.4s ease-in-out,top 2.4s ease-in-out;
      left:50%;top:50%;transform:translate(-50%,-50%);cursor:pointer;-webkit-tap-highlight-color:transparent;user-select:none}
#balao{position:absolute;left:8px;right:8px;top:8px;background:#fff;color:#111;border:3px solid #111;border-radius:14px;
       padding:8px 12px;font-size:15px;line-height:1.3;display:none;z-index:2}
#barra{position:absolute;left:0;right:0;bottom:0;height:56px;display:flex;gap:8px;padding:8px;background:#16131b;border-top:2px solid var(--verde)}
#txt{flex:1;min-width:0;border-radius:10px;border:1px solid #444;background:#0d0b10;color:var(--texto);padding:0 10px;font-size:16px}
#env{border:0;border-radius:10px;background:var(--verde);color:#071;font-weight:700;padding:0 14px;font-size:15px}
#off{position:absolute;right:8px;bottom:64px;font-size:12px;color:#999;display:none}
</style></head><body>
<div id="palco"><div id="balao"></div><img id="nexo" alt="Tanya" draggable="false"><div id="off">sem conexão com a Tanya</div></div>
<form id="barra"><input id="txt" placeholder="Escreve pra ela..." autocomplete="off"><button id="env">Enviar</button></form>
<script>
const img=document.getElementById('nexo'),balao=document.getElementById('balao'),off=document.getElementById('off');
let anims={},atual='parada',inicio=0,cache={},parado=true,ultimoPasseio=Date.now();
function src(n,i){return '/s/'+n+'/'+i+'.png'}
function preload(){for(const n in anims){for(let i=0;i<anims[n];i++){const im=new Image();im.src=src(n,i);cache[n+i]=im}}}
fetch('/sprites.json').then(r=>r.json()).then(j=>{anims=j;preload()});
function desenhar(){const n=anims[atual]?atual:'parada';const q=anims[n]||1;const i=Math.floor((Date.now()-inicio)/125)%q;
  const s=src(n,i);if(!img.src.endsWith(s))img.src=s;requestAnimationFrame(desenhar)}
requestAnimationFrame(desenhar);
async function estado(){try{const r=await fetch('/estado',{cache:'no-store'});const e=await r.json();off.style.display='none';
  if(e.anim!==atual){atual=e.anim;inicio=Date.now()}
  parado=(e.anim==='parada');
  if(e.balao){balao.textContent=e.balao;balao.style.display='block'}else{balao.style.display='none'}
}catch(_){off.style.display='block'}setTimeout(estado,150)}
estado();
function passear(){const p=document.getElementById('palco').getBoundingClientRect();
  if(parado&&Date.now()-ultimoPasseio>15000){ultimoPasseio=Date.now();
    const w=img.offsetWidth,h=img.offsetHeight;
    img.style.transform='none';
    img.style.left=Math.max(0,Math.random()*(p.width-w))+'px';img.style.top=Math.max(40,Math.random()*(p.height-h))+'px'}
  setTimeout(passear,3000)}
passear();
img.addEventListener('click',()=>fetch('/tocar',{method:'POST'}));
document.getElementById('barra').addEventListener('submit',ev=>{ev.preventDefault();const t=document.getElementById('txt');
  const v=t.value.trim();if(!v)return;fetch('/digitar',{method:'POST',body:v});t.value=''});
</script></body></html>"""


class AvatarWeb(Avatar):
    """Mesmo controle do Avatar (estado, humor, reagir, dizer...), mas desenhado numa página local."""

    def __init__(self):
        super().__init__()
        self._balao_texto = ""
        self._servidor = None
        self.porta = int(os.getenv("ASSISTENTE_AVATAR_PORTA", "8765") or 8765)

    def iniciar(self) -> bool:
        if os.getenv("ASSISTENTE_AVATAR", "1").strip() == "0":
            return False
        partes: dict[str, int] = {}
        self._arquivos: dict[tuple, str] = {}
        for arq in PASTA_SPRITES.glob("*.png"):
            m = re.fullmatch(r"(.+)_(\d+)", arq.stem)
            nome, ordem = (m.group(1), int(m.group(2))) if m else (arq.stem, 0)
            partes[nome] = max(partes.get(nome, 0), ordem + 1)
            self._arquivos[(nome, ordem)] = str(arq)
        if "parada" not in partes:
            print(f"  [avatar] não achei os desenhos em {PASTA_SPRITES}")
            return False
        self._contagem = partes
        self._sprites = {n: [b"x"] * q for n, q in partes.items()}  # o _quadro() só precisa saber o que existe
        avatar = self

        class Pedido(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def _enviar(self, codigo, tipo, corpo: bytes):
                self.send_response(codigo)
                self.send_header("Content-Type", tipo)
                self.send_header("Cache-Control", "no-store" if tipo.startswith("application/json") else "max-age=3600")
                self.end_headers()
                self.wfile.write(corpo)

            def do_GET(self):
                if self.path in ("/", "/index.html"):
                    return self._enviar(200, "text/html; charset=utf-8", PAGINA.encode())
                if self.path == "/sprites.json":
                    return self._enviar(200, "application/json", json.dumps(avatar._contagem).encode())
                if self.path.startswith("/estado"):
                    return self._enviar(200, "application/json", json.dumps(avatar._estado_atual()).encode())
                m = re.fullmatch(r"/s/([\w-]+)/(\d+)\.png", self.path)
                if m and (m.group(1), int(m.group(2))) in avatar._arquivos:
                    with open(avatar._arquivos[(m.group(1), int(m.group(2)))], "rb") as f:
                        return self._enviar(200, "image/png", f.read())
                self._enviar(404, "text/plain", b"nada aqui")

            def do_POST(self):
                tamanho = int(self.headers.get("Content-Length", 0) or 0)
                corpo = self.rfile.read(min(tamanho, 4000)).decode("utf-8", "replace").strip()
                if self.path == "/tocar":
                    avatar.reagir("susto", 0.8)
                    if avatar.ao_tocar:
                        avatar.ao_tocar()
                elif self.path == "/digitar" and corpo and avatar.ao_digitar:
                    avatar.reagir("ok", 1.2)
                    avatar.ao_digitar(corpo[:1000])
                self._enviar(200, "application/json", b"{}")

        try:
            self._servidor = ThreadingHTTPServer(("127.0.0.1", self.porta), Pedido)
        except OSError as e:
            print(f"  [avatar] não consegui abrir a porta {self.porta}: {e}")
            return False
        threading.Thread(target=self._servidor.serve_forever, daemon=True).start()
        self.ativo = True
        url = f"http://127.0.0.1:{self.porta}"
        print(f"  [avatar] janela da Tanya: {url}")
        print("  [dica] Samsung: Recentes > toque no ícone do navegador > 'Abrir em exibição pop-up'.")
        if os.getenv("ASSISTENTE_AVATAR_ABRIR", "1").strip() != "0":
            for cmd in (["termux-open-url", url], ["am", "start", "-a", "android.intent.action.VIEW", "-d", url]):
                if shutil.which(cmd[0]):
                    subprocess.run(cmd, capture_output=True, timeout=15)
                    break
        return True

    def parar(self) -> None:
        self.ativo = False
        if self._servidor:
            self._servidor.shutdown()
            self._servidor = None

    def dizer(self, texto: str, segundos: float = 6.0) -> None:
        texto = texto if len(texto) <= 140 else texto[:137] + "..."
        self._balao_texto, self._balao_ate = texto, time.time() + segundos

    def esconder(self, sim: bool = True) -> None:
        pass

    def _estado_atual(self) -> dict:
        agora = time.time()
        if self._balao_ate and agora > self._balao_ate:
            self._balao_texto, self._balao_ate = "", 0.0
        if self._destino is None and self._estado == "parada" and self._humor == "normal" and agora >= self._emote_em:
            import random
            self.reagir(random.choice(("curiosa", "orelhas", "entediada", "pensar_gesto", "contente", "paz")),
                        random.uniform(2.5, 4))
            self._emote_em = agora + random.uniform(45, 120)
        return {"anim": self._quadro(agora), "balao": self._balao_texto}
