"""Motor da Tanya: roda o cérebro dela direto no llama.cpp (código aberto, licença MIT), sem o Ollama.

  python motor.py --instalar   copia o motor e o cérebro para ~/.tanya-motor (uma vez)
  python motor.py              liga o motor e deixa ligado

Só atende este computador (127.0.0.1) e exige a chave gerada na instalação.
"""
import atexit
import os
import secrets
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

PASTA = Path(os.getenv("TANYA_MOTOR_PASTA", "") or Path.home() / ".tanya-motor")
EXE = PASTA / "bin" / ("llama-server.exe" if os.name == "nt" else "llama-server")
CEREBRO = PASTA / "tanya.gguf"
OLHOS = PASTA / "tanya-olhos.gguf"
PORTA = int(os.getenv("TANYA_MOTOR_PORTA", "11500") or 11500)
URL = f"http://127.0.0.1:{PORTA}/v1"
CONTEXTO = int(os.getenv("TANYA_CONTEXTO", "12288") or 12288)
_processo = None


def instalado() -> bool:
    return EXE.exists() and CEREBRO.exists()


def chave() -> str:
    arq = PASTA / "chave"
    if not arq.exists():
        PASTA.mkdir(parents=True, exist_ok=True)
        arq.write_text(secrets.token_urlsafe(32), encoding="utf-8")
    return arq.read_text(encoding="utf-8").strip()


def _blobs_do_modelo(modelo: str) -> list[Path]:
    """Onde o Ollama guardou os arquivos do modelo (usado só na instalação, com o Ollama aberto)."""
    ficha = subprocess.run(["ollama", "show", modelo, "--modelfile"], capture_output=True, text=True,
                           encoding="utf-8", check=True).stdout
    return [Path(l[5:].strip()) for l in ficha.splitlines() if l.startswith("FROM ") and "sha256" in l]


def instalar(modelo: str = "tanya:4b-v2") -> None:
    origem = Path(os.getenv("LOCALAPPDATA", "")) / "Programs/Ollama/lib/ollama"
    if not (origem / "llama-server.exe").exists():
        raise SystemExit("Não achei o llama-server. Baixe o llama.cpp e ponha em " + str(EXE.parent))
    EXE.parent.mkdir(parents=True, exist_ok=True)
    for arq in [*origem.iterdir(), *(origem / "cuda_v13").glob("*")]:
        if arq.is_file() and (arq.suffix == ".dll" or arq.name == "llama-server.exe" or "LICENSE" in arq.name):
            shutil.copy2(arq, EXE.parent / arq.name)
    blobs = sorted(_blobs_do_modelo(modelo), key=lambda a: a.stat().st_size, reverse=True)
    shutil.copy2(blobs[0], CEREBRO)
    if len(blobs) > 1:
        shutil.copy2(blobs[1], OLHOS)
    chave()
    print(f"Motor e cérebro ({modelo}) em {PASTA}")


def vivo() -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORTA}/health", timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


def ligar(espera: int = 120) -> str:
    """Garante o motor ligado e devolve o endereço dele."""
    global _processo
    if vivo():
        return URL
    if not instalado():
        raise RuntimeError("Motor não instalado. Rode: python motor.py --instalar")
    if _processo is None or _processo.poll() is not None:
        comando = [str(EXE), "-m", str(CEREBRO), "--host", "127.0.0.1", "--port", str(PORTA),
                   "-c", str(CONTEXTO), "-ngl", "99", "--jinja", "--alias", "tanya"]
        if OLHOS.exists():
            comando += ["--mmproj", str(OLHOS)]
        with open(PASTA / "motor.log", "w", encoding="utf-8") as registro:
            # a chave vai pelo ambiente, para não aparecer na lista de processos.
            # Fica na mesma tela preta: fechar a tela desliga o motor junto
            _processo = subprocess.Popen(comando, stdout=registro, stderr=subprocess.STDOUT,
                                         env={**os.environ, "LLAMA_API_KEY": chave()})
        atexit.register(desligar)
    fim = time.time() + espera
    while time.time() < fim:
        if vivo():
            return URL
        if _processo.poll() is not None:
            break
        time.sleep(1)
    raise RuntimeError(f"O motor não ligou; veja {PASTA / 'motor.log'}")


def desligar() -> None:
    if _processo and _processo.poll() is None:
        _processo.terminate()


if __name__ == "__main__":
    if "--instalar" in sys.argv:
        instalar(next((a for a in sys.argv[1:] if not a.startswith("--")), "tanya:4b-v2"))
    else:
        print("ligando...", ligar())
        try:
            _processo and _processo.wait()
        except KeyboardInterrupt:
            pass
