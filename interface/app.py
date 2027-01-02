"""A janela da Tanya: conversa, rostos, editor, terminal e medidores, no motor próprio.

  python interface/app.py           abre a janela
  python interface/app.py --sem-janela   só o servidor (mostra o endereço)

Só atende este computador (127.0.0.1); toda chamada exige o código gerado ao abrir.
"""
import base64
import json
import os
import queue
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ.setdefault("TANYA_MOTOR", "proprio")

import psutil

import assistente
import motor

TELA = Path(__file__).resolve().parent / "index.html"
ROSTOS = Path(__file__).resolve().parent / "rostos"
OFICINA = RAIZ / "Oficina"  # onde ficam os arquivos do editor e onde o terminal começa
TOKEN = secrets.token_urlsafe(24)

eventos: list[dict] = []
pedidos: queue.Queue = queue.Queue()
estado = {"fase": "ligando", "rosto": "dormindo", "pergunta": None}
_resposta = {"sim": False}
_respondeu = threading.Event()
_falar_original = assistente.falar

HUMORES = [  # a primeira que bater na resposta dela vira o rosto
    ("chorando", r"chorei|chorando"),
    ("triste", r"que pena|sinto muito|triste|lamento"),
    ("nervosa", r"desculp|foi mal|errei|ops"),
    ("confusa", r"não entendi|como assim|confus"),
    ("brava", r"não vou|nem pensar|absurdo|irritad"),
    ("rindo", r"k{3,}|haha|rsrs|engraçad"),
    ("encantada", r"incrível|amei|adorei|perfeito|maravilh"),
    ("orgulhosa", r"consegui|deu certo|passaram|concluíd|prontinho|tudo certo"),
    ("piscando", r"deixa comigo|pode deixar|combinado"),
    ("curiosa", r"\?\s*$"),
]


def rosto_para(texto: str) -> str:
    baixo = texto.lower()
    return next((nome for nome, padrao in HUMORES if re.search(padrao, baixo)), "feliz")


def emitir(tipo: str, texto: str) -> None:
    eventos.append({"n": len(eventos) + 1, "tipo": tipo, "texto": texto, "hora": time.strftime("%H:%M")})


def falar(texto: str) -> None:
    """Escreve na janela e, se a voz estiver ligada, fala."""
    if not texto:
        return
    emitir("tanya", texto)
    estado.update(fase="falando", rosto=rosto_para(texto))
    if not assistente.sem_voz():
        try:
            _falar_original(texto)
        except Exception as e:  # sem voz ela continua escrevendo
            print(f"  [voz] {e}")


def perguntar(texto: str) -> bool:
    """O 'posso?' dela vira dois botões na janela. Sem resposta em 5 minutos é não."""
    _respondeu.clear()
    _resposta["sim"] = False
    estado.update(pergunta=texto, rosto="curiosa", fase="perguntando")
    _respondeu.wait(300)
    estado.update(pergunta=None, fase="agindo", rosto="pensando")
    return _resposta["sim"]


def trabalhar() -> None:
    """Uma conversa de cada vez."""
    try:
        motor.ligar()
        estado.update(fase="pronta", rosto="neutra")
    except Exception as e:
        emitir("saida", f"O motor não ligou: {e}")
        estado.update(fase="erro", rosto="triste")
    while True:
        fala = pedidos.get()
        estado.update(fase="pensando", rosto="pensando")
        try:
            if assistente.comando_de_voz(fala):
                falar("Voz desligada." if assistente.sem_voz() else "Voz ligada.")
            else:
                falar(assistente.pensar(fala))
                assistente.executar_acoes_pendentes()
        except Exception as e:
            emitir("saida", f"Deu ruim: {e}")
            estado.update(rosto="nervosa")
        if pedidos.empty():
            estado["fase"] = "pronta"


def preparar_tanya() -> None:
    assistente.falar = falar
    assistente.perguntar = perguntar
    assistente.MODO_TEXTO = True
    crua = assistente.executar_acao_crua

    def acao(tipo, valor):
        emitir("acao", f"{tipo}: {valor[:80]}")
        estado.update(fase="agindo", rosto="esperta")
        saida = crua(tipo, valor)
        if tipo in ("comando", "terminal") and saida:
            emitir("saida", saida[-4000:])
        return saida

    assistente.executar_acao_crua = acao
    assistente.preparar_cofre()
    assistente.ligar_capacidades()
    assistente.nova_conversa()


def medidores() -> dict:
    m = {"CPU": f"{psutil.cpu_percent():.0f}%", "RAM": f"{psutil.virtual_memory().percent:.0f}%"}
    if shutil.which("nvidia-smi"):
        try:
            saida = subprocess.run(
                ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu",
                 "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.split(",")
            uso, usada, total, temp = (round(float(x)) for x in saida[:4])
            m = {"GPU": f"{uso}%", "VRAM": f"{usada / 1024:.1f}/{total / 1024:.0f} GB", "TEMP": f"{temp}°C", **m}
        except (ValueError, OSError, subprocess.SubprocessError):
            pass
    return m


def arquivo(nome: str) -> Path:
    """Só arquivos soltos dentro da Oficina."""
    if not re.fullmatch(r"[\w\- .]{1,80}", nome or "") or nome.startswith("."):
        raise ValueError("nome de arquivo inválido")
    return OFICINA / nome


def executar(comando: list, limite: int = 60) -> str:
    try:
        r = subprocess.run(comando, cwd=OFICINA, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=limite, env={**os.environ, "PYTHONIOENCODING": "utf-8"},
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return f"Passou de {limite} s e eu parei."
    return ((r.stdout + r.stderr).strip() or f"(sem saída, código {r.returncode})")[-6000:]


def ler_automacoes() -> list:
    try:
        return json.loads((OFICINA / ".automacoes.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def gravar_automacoes(lista: list) -> None:
    (OFICINA / ".automacoes.json").write_text(json.dumps(lista, ensure_ascii=False, indent=1), encoding="utf-8")


def rodar_automacoes(agora: float) -> None:
    """Na hora marcada, o pedido entra na conversa como se ele tivesse escrito."""
    lista = ler_automacoes()
    for a in lista:
        if agora >= a["proxima"]:
            a["proxima"] = agora + a["minutos"] * 60
            emitir("acao", f"automação: {a['pedido'][:80]}")
            pedidos.put(a["pedido"])
            gravar_automacoes(lista)


def relogio() -> None:
    while True:
        time.sleep(15)
        if estado["fase"] == "pronta":
            rodar_automacoes(time.time())


def ramo_git() -> str:
    try:
        return (RAIZ / ".git" / "HEAD").read_text(encoding="utf-8").strip().rsplit("/", 1)[-1]
    except OSError:
        return "-"


def acao_da_tela(caminho: str, d: dict) -> dict:
    if caminho == "/api/falar":
        texto = str(d.get("texto", "")).strip()[:20000]
        anexo = d.get("anexo") or {}
        if texto or anexo:
            nome = str(anexo.get("nome", ""))[:80]
            emitir("voce", texto + (f"\n📎 {nome}" if anexo else ""))
            if anexo:
                texto = (f"{texto or 'Olhe este arquivo.'}\n\nArquivo anexado, {nome}:\n"
                         f"{str(anexo.get('conteudo', ''))[:15000]}")
            pedidos.put(texto)
    elif caminho == "/api/ouvir":
        audio = base64.b64decode(str(d.get("audio", "")), validate=True)
        try:
            return {"texto": assistente.transcrever_local(audio).strip()}
        except Exception as e:
            print(f"  [ouvido] {e}")
            return {"texto": "", "erro_ouvido": "Não consegui transcrever o áudio."}
    elif caminho == "/api/automacoes":
        lista = ler_automacoes()
        if d.get("pedido"):
            minutos = max(1, min(int(d.get("minutos", 60)), 10080))
            lista.append({"pedido": str(d["pedido"])[:500], "minutos": minutos,
                          "proxima": time.time() + minutos * 60})
            gravar_automacoes(lista)
        elif isinstance(d.get("apagar"), int) and 0 <= d["apagar"] < len(lista):
            del lista[d["apagar"]]
            gravar_automacoes(lista)
        return {"automacoes": lista}
    elif caminho == "/api/sobre":
        return {"ramo": ramo_git(), "python": f"{sys.version_info.major}.{sys.version_info.minor}",
                "memoria": sum(1 for _ in assistente.COFRE.rglob("*.md"))}
    elif caminho == "/api/responder":
        _resposta["sim"] = d.get("sim") is True
        _respondeu.set()
    elif caminho == "/api/voz":
        assistente.comando_de_voz("liga a voz" if d.get("ligada") else "desliga a voz")
    elif caminho == "/api/arquivos":
        return {"arquivos": sorted(a.name for a in OFICINA.iterdir()
                                    if a.is_file() and not a.name.startswith("."))}
    elif caminho == "/api/ler":
        return {"texto": arquivo(d.get("nome")).read_text(encoding="utf-8", errors="replace")}
    elif caminho == "/api/salvar":
        arquivo(d.get("nome")).write_text(str(d.get("texto", "")), encoding="utf-8", newline="\n")
    elif caminho == "/api/rodar":
        alvo = arquivo(d.get("nome"))
        if alvo.suffix != ".py":
            return {"saida": "Por enquanto eu só executo arquivos .py."}
        saida = executar([sys.executable, alvo.name])
        estado["rosto"] = "nervosa" if "Traceback" in saida else "orgulhosa"
        return {"saida": saida}
    elif caminho == "/api/terminal":
        comando = str(d.get("comando", "")).strip()
        shell = ["powershell", "-NoProfile", "-Command"] if os.name == "nt" else ["sh", "-c"]
        return {"saida": executar([*shell, comando])}
    return {"ok": True}


class Servidor(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _enviar(self, corpo: bytes, tipo: str = "application/json", codigo: int = 200) -> None:
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corpo)

    def _casa(self) -> bool:  # outro site não consegue falar com ela, nem trocando o DNS
        porta = self.server.server_address[1]
        return self.headers.get("Host") in (f"127.0.0.1:{porta}", f"localhost:{porta}")

    def do_GET(self):
        if not self._casa():
            return self._enviar(b"{}", codigo=403)
        if self.path == "/":
            return self._enviar(TELA.read_bytes(), "text/html; charset=utf-8")
        m = re.fullmatch(r"/rostos/([a-z]+)\.png", self.path)
        if m and (ROSTOS / f"{m[1]}.png").exists():
            return self._enviar((ROSTOS / f"{m[1]}.png").read_bytes(), "image/png")
        self._enviar(b"{}", codigo=404)

    def do_POST(self):
        if not self._casa() or not secrets.compare_digest(self.headers.get("X-Tanya", ""), TOKEN):
            return self._enviar(b"{}", codigo=403)
        try:
            d = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 8_000_000)) or b"{}")
            if self.path == "/api/estado":
                r = {**estado, "eventos": eventos[int(d.get("desde", 0)):], "medidores": medidores(),
                     "voz": not assistente.sem_voz()}
            else:
                r = acao_da_tela(self.path, d)
        except (ValueError, OSError) as e:
            return self._enviar(json.dumps({"erro": str(e)}).encode(), codigo=400)
        self._enviar(json.dumps(r).encode())


def abrir_janela(endereco: str) -> None:
    edge = shutil.which("msedge") or r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
    if Path(edge).exists():
        subprocess.Popen([edge, f"--app={endereco}", "--window-size=1200,760"])
    else:
        import webbrowser
        webbrowser.open(endereco)


def main() -> None:
    OFICINA.mkdir(exist_ok=True)
    preparar_tanya()
    servidor = ThreadingHTTPServer(("127.0.0.1", int(os.getenv("TANYA_PORTA", "0") or 0)), Servidor)
    endereco = f"http://127.0.0.1:{servidor.server_address[1]}/#{TOKEN}"
    threading.Thread(target=trabalhar, daemon=True).start()
    threading.Thread(target=relogio, daemon=True).start()
    if "--sem-janela" in sys.argv:
        print(endereco, flush=True)
    else:
        print("A janela da Tanya está aberta. Feche esta tela preta para desligar ela.")
        abrir_janela(endereco)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        motor.desligar()


if __name__ == "__main__":
    main()
