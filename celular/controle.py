"""Controlar a Tanya fora do Termux: notificação fixa com botões e atalho na tela inicial.

- Notificação "Tanya" com botões: Pausar/Ouvir, Calar e Desligar (funciona com o Termux fechado/em segundo plano).
- Atalho ~/.shortcuts/Tanya.sh: com o widget do Termux na tela inicial, um toque liga a Tanya.
Os botões escrevem no arquivo ~/.tanya-controle, que a Tanya lê a cada meio segundo.
"""

import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

ARQ = Path.home() / ".tanya-controle"
ID = "tanya"


def notificar(texto: str = "Ouvindo. Pode falar.", pausada: bool = False) -> None:
    if not shutil.which("termux-notification"):
        return
    escrever = f"echo {{}} >> '{ARQ}'"
    try:
        _mostrar(texto, pausada, escrever)
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"  [controle] não consegui atualizar a notificação: {e}")


def _mostrar(texto: str, pausada: bool, escrever: str) -> None:
    subprocess.run([
        "termux-notification", "--id", ID, "--ongoing", "--alert-once", "--priority", "low",
        "--title", "Tanya" + (" (pausada)" if pausada else ""), "--content", texto,
        "--button1", "Ouvir" if pausada else "Pausar", "--button1-action", escrever.format("retomar" if pausada else "pausar"),
        "--button2", "Calar", "--button2-action", escrever.format("calar"),
        "--button3", "Desligar", "--button3-action", escrever.format("desligar"),
    ], capture_output=True, timeout=15)


def remover() -> None:
    if shutil.which("termux-notification-remove"):
        try:
            subprocess.run(["termux-notification-remove", ID], capture_output=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            pass


def criar_atalho() -> None:
    """Atalho para o widget do Termux (tela inicial > widgets > Termux)."""
    pasta = Path.home() / ".shortcuts"
    arq = pasta / "Tanya.sh"
    if arq.exists():
        return
    pasta.mkdir(exist_ok=True)
    arq.write_text("#!/data/data/com.termux/files/usr/bin/bash\ntermux-wake-lock\ncd ~/tanya && python assistente.py\n",
                   encoding="utf-8")
    arq.chmod(0o755)
    print("  [controle] atalho criado: coloque o widget do Termux na tela inicial e toque em 'Tanya.sh'")


def ouvir_botoes(acoes: dict) -> None:
    """acoes: {"pausar": f, "retomar": f, "calar": f, "desligar": f}"""
    ARQ.write_text("", encoding="utf-8")

    def laco():
        pos = 0
        while True:
            time.sleep(0.5)
            try:
                if ARQ.stat().st_size < pos:
                    pos = 0
                with open(ARQ, encoding="utf-8") as f:
                    f.seek(pos)
                    linhas = f.read().split()
                    pos = f.tell()
            except OSError:
                continue
            for cmd in linhas:
                f2 = acoes.get(cmd.strip())
                if f2:
                    try:
                        f2()
                    except Exception as e:
                        print(f"  [controle] {cmd}: {e}")
    threading.Thread(target=laco, daemon=True).start()
